"""ESRM 동기화 서비스: 송신(outbound)·수신(inbound)·재시도·로그 기록."""
import json
import threading
from datetime import datetime, timedelta

from flask import current_app

from ..extensions import db
from ..models import ChecklistItem, Employee, ESRMSyncLog, Task
from ..utils import change_context
from .adapters import ESRMError, get_adapter

_sync_lock = threading.Lock()


# ---------------------------------------------------------------- payload
def employee_payload(e: Employee) -> dict:
    return {
        "emp_no": e.emp_no, "name_ko": e.name_ko, "name_en": e.name_en, "nationality": e.nationality,
        "department": e.department, "position": e.position, "hire_date": str(e.hire_date),
        "visa_type": e.visa_type, "visa_expiry": str(e.visa_expiry), "address": e.address,
        "phone": e.phone, "email": e.email, "stage": e.stage.code if e.stage else None,
        "is_active": e.is_active,
    }


def checklist_payload(i: ChecklistItem) -> dict:
    return {
        "id": i.id, "employee_esrm_id": i.employee.esrm_id, "emp_no": i.employee.emp_no, "title": i.title,
        "status": i.status, "due_date": str(i.due_date) if i.due_date else None,
        "completed_at": str(i.completed_at) if i.completed_at else None,
    }


def task_payload(t: Task) -> dict:
    return {
        "id": t.id, "employee_esrm_id": t.employee.esrm_id, "emp_no": t.employee.emp_no, "name": t.name,
        "start_date": str(t.start_date), "end_date": str(t.end_date), "progress": t.progress,
    }


def _log(direction, trigger, etype, eid, status, payload=None, error=None, retry_count=0):
    db.session.add(ESRMSyncLog(
        direction=direction, trigger=trigger, entity_type=etype, entity_id=eid, status=status,
        payload=json.dumps(payload, ensure_ascii=False, default=str)[:2000] if payload else None,
        error_message=error, retry_count=retry_count,
    ))
    if status == "success" and etype and eid:
        # 같은 대상의 이전 실패는 해결된 것으로 표시
        ESRMSyncLog.query.filter_by(entity_type=etype, entity_id=eid, status="failed", resolved=False).update(
            {"resolved": True}
        )


# ---------------------------------------------------------------- outbound
def push_entity(etype, eid, trigger="auto", retry_count=0) -> bool:
    adapter = get_adapter()
    model = {"employee": Employee, "checklist_item": ChecklistItem, "task": Task}[etype]
    obj = db.session.get(model, eid)
    if obj is None:
        return False
    payload = None
    try:
        with change_context("esrm", "ESRM"):
            if etype == "employee":
                payload = employee_payload(obj)
                if obj.esrm_id:
                    adapter.update_employee(obj.esrm_id, payload)
                else:
                    obj.esrm_id = adapter.create_employee(payload)
            elif etype == "checklist_item":
                payload = checklist_payload(obj)
                adapter.push_checklist_status(payload)
            else:
                payload = task_payload(obj)
                adapter.push_task_result(payload)
            _log("outbound", trigger, etype, eid, "success", payload, retry_count=retry_count)
            db.session.commit()
        return True
    except (ESRMError, Exception) as e:  # noqa: BLE001
        db.session.rollback()
        _log("outbound", trigger, etype, eid, "failed", payload, str(e), retry_count=retry_count)
        db.session.commit()
        return False


def push_entities(pending, trigger="auto"):
    with _sync_lock:
        for etype, eid in pending:
            push_entity(etype, eid, trigger)


def push_entities_async(app, pending):
    """커밋 직후 호출. 화면 응답을 막지 않도록 별도 스레드에서 전송한다."""
    def run():
        with app.app_context():
            try:
                push_entities(pending)
            finally:
                db.session.remove()

    if app.testing:
        run()
    else:
        threading.Thread(target=run, daemon=True).start()


# ---------------------------------------------------------------- inbound
def pull_changes(trigger="manual") -> dict:
    adapter = get_adapter()
    last = (ESRMSyncLog.query.filter_by(direction="inbound", status="success")
            .order_by(ESRMSyncLog.synced_at.desc()).first())
    since = last.synced_at if last else datetime.now() - timedelta(days=1)
    known = [e.esrm_id for e in Employee.query.filter(Employee.esrm_id.isnot(None), Employee.is_active.is_(True))]
    result = {"applied": 0, "skipped": 0, "failed": 0}
    try:
        changes = adapter.fetch_changes(since, known)
    except (ESRMError, Exception) as e:  # noqa: BLE001
        _log("inbound", trigger, "changes", None, "failed", None, str(e))
        db.session.commit()
        result["failed"] += 1
        return result

    allowed = {"phone", "email", "address", "visa_expiry", "department", "position"}
    for ch in changes:
        emp = Employee.query.filter_by(esrm_id=ch.get("esrm_id")).first()
        if not emp or ch.get("entity") != "employee":
            result["skipped"] += 1
            continue
        try:
            remote_ts = datetime.fromisoformat(ch.get("updated_at"))
        except (TypeError, ValueError):
            remote_ts = datetime.now()
        # 충돌 규칙: 최근 수정 시각이 늦은 쪽 우선
        if emp.updated_at and emp.updated_at > remote_ts:
            _log("inbound", trigger, "employee", emp.id, "success", {**ch, "note": "로컬이 더 최신이라 반영하지 않음"})
            result["skipped"] += 1
            continue
        with change_context("esrm", "ESRM"):
            for field, value in (ch.get("fields") or {}).items():
                if field not in allowed:
                    continue
                if field == "visa_expiry":
                    value = datetime.fromisoformat(value).date()
                setattr(emp, field, value)
            _log("inbound", trigger, "employee", emp.id, "success", ch)
            db.session.commit()
        result["applied"] += 1
    if not changes:
        _log("inbound", trigger, "changes", None, "success", {"note": "변경 없음"})
        db.session.commit()
    return result


# ---------------------------------------------------------------- 전체 동기화
def retry_failed(trigger="retry") -> int:
    failed = (ESRMSyncLog.query.filter_by(direction="outbound", status="failed", resolved=False)
              .filter(ESRMSyncLog.synced_at >= datetime.now() - timedelta(days=7))
              .filter(ESRMSyncLog.retry_count < 5).all())
    seen, ok = set(), 0
    for log in failed:
        key = (log.entity_type, log.entity_id)
        if key in seen or not log.entity_id:
            continue
        seen.add(key)
        log.resolved = True  # 새 시도 결과가 새 로그로 남는다
        db.session.commit()
        if push_entity(log.entity_type, log.entity_id, trigger, retry_count=log.retry_count + 1):
            ok += 1
    return ok


def sync_all(trigger="manual") -> dict:
    with _sync_lock:
        with change_context("esrm", "ESRM"):
            pulled = pull_changes(trigger)
            retried = retry_failed("retry")
            new = 0
            for emp in Employee.query.filter(Employee.esrm_id.is_(None), Employee.is_active.is_(True)).all():
                if push_entity("employee", emp.id, trigger):
                    new += 1
    current_app.logger.info("ESRM 동기화(%s): %s, 재시도 성공 %s, 신규 등록 %s", trigger, pulled, retried, new)
    return {**pulled, "retried": retried, "registered": new}


def sync_status() -> dict:
    last_ok = ESRMSyncLog.query.filter_by(status="success").order_by(ESRMSyncLog.synced_at.desc()).first()
    since = datetime.now() - timedelta(hours=24)
    failed_24h = ESRMSyncLog.query.filter(ESRMSyncLog.status == "failed", ESRMSyncLog.synced_at >= since).count()
    unresolved = ESRMSyncLog.query.filter_by(status="failed", resolved=False).count()
    return {
        "mode": get_adapter().name, "last_success": last_ok.synced_at if last_ok else None,
        "failed_24h": failed_24h, "unresolved": unresolved,
        "interval": current_app.config.get("ESRM_SYNC_INTERVAL_MIN"),
    }
