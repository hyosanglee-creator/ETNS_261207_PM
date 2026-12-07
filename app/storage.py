"""업로드 파일 저장소.

- SUPABASE_URL · SUPABASE_SERVICE_ROLE_KEY 가 설정되어 있으면 Supabase Storage(비공개 버킷)에 저장한다.
  → Vercel 처럼 디스크가 임시인 환경에서도 파일이 남는다.
- 없으면 UPLOAD_FOLDER (기본 uploads/) 에 저장한다.

경로(rel_path)는 "직원ID/파일명", "clients/고객사ID/파일명" 처럼 슬래시로 구분한다.
"""
import io
import mimetypes
from pathlib import Path
from urllib.parse import quote

from flask import abort, current_app, send_file


def _supabase():
    cfg = current_app.config
    url, key = cfg.get("SUPABASE_URL"), cfg.get("SUPABASE_SERVICE_ROLE_KEY")
    if url and key:
        return url.rstrip("/"), key, cfg.get("SUPABASE_STORAGE_BUCKET") or "uploads"
    return None


def using_supabase():
    return _supabase() is not None


def _headers(key, **extra):
    return {"apikey": key, "Authorization": f"Bearer {key}", **extra}


def _object_url(base, bucket, rel_path):
    return f"{base}/storage/v1/object/{bucket}/{quote(rel_path)}"


def save(file_storage, rel_path):
    """werkzeug FileStorage 를 rel_path 에 저장"""
    sb = _supabase()
    if sb:
        import requests

        base, key, bucket = sb
        data = file_storage.read()
        ctype = file_storage.mimetype or mimetypes.guess_type(rel_path)[0] or "application/octet-stream"
        r = requests.post(_object_url(base, bucket, rel_path), data=data, timeout=30,
                          headers=_headers(key, **{"Content-Type": ctype, "x-upsert": "true"}))
        if r.status_code >= 300:
            current_app.logger.error("Storage 업로드 실패 %s: %s %s", rel_path, r.status_code, r.text[:200])
            raise ValueError("파일을 저장하지 못했습니다. 잠시 후 다시 시도해 주세요.")
        return
    path = Path(current_app.config["UPLOAD_FOLDER"]) / rel_path
    path.parent.mkdir(parents=True, exist_ok=True)
    file_storage.save(path)


def send(rel_path, download_name):
    """rel_path 의 파일을 첨부파일로 내려준다 (없으면 404)"""
    sb = _supabase()
    if sb:
        import requests

        base, key, bucket = sb
        r = requests.get(_object_url(base, bucket, rel_path), headers=_headers(key), timeout=30)
        if r.status_code != 200:
            abort(404)
        ctype = r.headers.get("Content-Type") or "application/octet-stream"
        return send_file(io.BytesIO(r.content), mimetype=ctype, as_attachment=True, download_name=download_name)
    path = Path(current_app.config["UPLOAD_FOLDER"]) / rel_path
    if not path.is_file():
        abort(404)
    return send_file(path, as_attachment=True, download_name=download_name)


def delete(rel_path):
    sb = _supabase()
    if sb:
        import requests

        base, key, bucket = sb
        requests.delete(f"{base}/storage/v1/object/{bucket}", headers=_headers(key), json={"prefixes": [rel_path]},
                        timeout=30)
        return
    path = Path(current_app.config["UPLOAD_FOLDER"]) / rel_path
    if path.is_file():
        path.unlink()
