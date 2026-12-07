"""ESRM 화면: 동기화 현황, 수동 동기화, 로그, 실패 재시도."""
from flask import Blueprint, flash, jsonify, redirect, render_template, request, url_for

from ..extensions import db
from ..listeners import log_activity
from ..models import ESRMSyncLog
from ..utils import admin_required, parse_date
from .service import push_entity, retry_failed, sync_all, sync_status

bp = Blueprint("esrm", __name__, url_prefix="/esrm")


@bp.route("/")
@admin_required
def index():
    a = request.args
    q = ESRMSyncLog.query
    if a.get("direction"):
        q = q.filter_by(direction=a["direction"])
    if a.get("status"):
        q = q.filter_by(status=a["status"])
    if a.get("unresolved") == "1":
        q = q.filter_by(status="failed", resolved=False)
    try:
        if a.get("start"):
            q = q.filter(ESRMSyncLog.synced_at >= parse_date(a["start"]))
        if a.get("end"):
            from datetime import datetime, timedelta

            q = q.filter(ESRMSyncLog.synced_at < datetime.combine(parse_date(a["end"]) + timedelta(days=1), datetime.min.time()))
    except ValueError:
        flash("날짜 형식이 올바르지 않습니다.", "warning")
    page = a.get("page", 1, type=int)
    pagination = q.order_by(ESRMSyncLog.synced_at.desc()).paginate(page=page, per_page=30, error_out=False)
    return render_template("esrm/index.html", status=sync_status(), pagination=pagination)


def _run_sync():
    result = sync_all("manual")
    log_activity("esrm_sync", f"ESRM 수동 동기화: 수신 반영 {result['applied']}건, 재시도 성공 {result['retried']}건, "
                 f"신규 등록 {result['registered']}건, 실패 {result['failed']}건", source="manual")
    db.session.commit()
    return result


@bp.route("/sync", methods=["POST"])
@admin_required
def sync():
    r = _run_sync()
    level = "warning" if r["failed"] else "success"
    flash(f"동기화 완료: 수신 반영 {r['applied']}건 · 건너뜀 {r['skipped']}건 · 재시도 성공 {r['retried']}건 · "
          f"신규 등록 {r['registered']}건 · 실패 {r['failed']}건", level)
    return redirect(request.referrer or url_for("esrm.index"))


@bp.route("/api/sync", methods=["POST"])
@admin_required
def api_sync():
    return jsonify({"ok": True, **_run_sync()})


@bp.route("/retry/<int:log_id>", methods=["POST"])
@admin_required
def retry(log_id):
    log = db.get_or_404(ESRMSyncLog, log_id)
    if log.direction == "outbound" and log.entity_id:
        log.resolved = True
        db.session.commit()
        ok = push_entity(log.entity_type, log.entity_id, "retry", retry_count=log.retry_count + 1)
        flash("재전송 성공" if ok else "재전송 실패: 로그를 확인하세요.", "success" if ok else "danger")
    else:
        r = sync_all("retry")
        flash(f"수신 재시도: 반영 {r['applied']}건, 실패 {r['failed']}건", "success" if not r["failed"] else "warning")
    return redirect(request.referrer or url_for("esrm.index"))


@bp.route("/retry-all", methods=["POST"])
@admin_required
def retry_all():
    ok = retry_failed("retry")
    # 수신 실패는 다시 수신을 시도하고 해결 처리
    ESRMSyncLog.query.filter_by(direction="inbound", status="failed", resolved=False).update({"resolved": True})
    db.session.commit()
    flash(f"실패 건 재시도: 성공 {ok}건", "success")
    return redirect(request.referrer or url_for("esrm.index"))
