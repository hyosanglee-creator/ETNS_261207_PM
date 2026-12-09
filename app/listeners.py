"""SQLAlchemy 이벤트 리스너: 변경 이력(activity_logs) 자동 기록 """
from datetime import date, datetime

from sqlalchemy import event, inspect
from sqlalchemy.orm import Session

from .extensions import db
from .models import (
    ActivityLog, Agency, Case, ChecklistItem, Client, ClientNote, DeadlineCheck, Employee, Law, LifecycleStage, PackageSend,
    HousingPreset, HousingReq, PackageTemplate, PersonNote, Playbook, Task, STATUS_LABELS,
)
from .utils import current_change_info

TRACKED = {
    Employee: "employee",
    ChecklistItem: "checklist_item",
    Task: "task",
    Case: "case",
    Law: "law",
    Playbook: "playbook",
    Client: "client",
    ClientNote: "client_note",
    DeadlineCheck: "deadline",
    PersonNote: "person_note",
    PackageSend: "package_send",
    PackageTemplate: "package_template",
    Agency: "agency",
    HousingReq: "housing_req",
    HousingPreset: "housing_preset",
}
IGNORE_FIELDS = {"created_at", "updated_at", "id"}

ENTITY_LABELS = {
    "employee": "직원", "checklist_item": "체크리스트", "task": "업무", "case": "사례",
    "law": "법령", "playbook": "플레이북", "client": "고객사", "client_note": "고객사 요청·계약",
    "deadline": "기한", "person_note": "사람 카드 기록", "package_send": "안내 묶음", "package_template": "패키지 템플릿",
    "agency": "기관", "housing_req": "집 요구사항", "housing_preset": "집 요구사항 기본 항목",
}
FIELD_LABELS = {
    "name_ko": "이름", "name_en": "영문 이름", "nationality": "국적", "department": "부서", "position": "직급",
    "hire_date": "입사일", "entry_date": "입국일", "visa_type": "비자", "visa_expiry": "비자 만료일",
    "contract_end": "계약 만료일", "resignation_date": "퇴사일", "address": "체류지", "phone": "전화",
    "email": "이메일", "language": "언어", "current_stage_id": "생애주기 단계", "manager_id": "담당 관리자",
    "is_active": "활성 여부", "status": "상태", "due_date": "기한", "completed_at": "완료일",
    "assignee_id": "담당자", "memo": "메모", "start_date": "시작일", "end_date": "종료일",
    "progress": "진행률", "title": "제목", "summary": "요약", "amended_on": "개정일", "needs_review": "검토 필요",
    "steps": "처리 경로", "result": "결과", "response": "대응 내용", "esrm_id": "ESRM ID",
    "stage_started_on": "단계 시작일", "client_id": "고객사", "chat_type": "메신저", "chat_id": "메신저 아이디", "importance": "중요도", "cost": "비용", "cost_paid": "비용 집행", "content": "내용", "source": "출처",
    "kind": "종류",
    "contract_start": "계약 시작일", "ccvi_issue_date": "사증발급인정서 발급일", "visa_issue_date": "사증 발급일",
    "planned_entry_date": "입국 예정일", "passport_expiry": "여권 만료일", "move_date": "이사일", "lease_end": "임대차 만료일",
    "planned_departure_date": "출국 예정일", "reloc_phase": "릴로케이션 단계", "contact_channel": "선호 연락 수단",
    "visa_notice_days": "만료 통보 일수", "housing_limit": "주택 지원 한도", "cost_policy": "비용 정책", "note_type": "분류",
    "requester": "요청자", "docs": "서류", "rule_code": "기한 규칙", "contract_end": "계약 만료일", "name": "이름", "description": "설명",
    "must": "필수 여부", "payer": "비용 부담", "category": "분류",
}


def _fmt(field, value):
    if value is None:
        return ""
    if isinstance(value, (date, datetime)):
        return value.isoformat()[:10]
    if field == "status":
        from .models import HOUSING_STATUS

        return STATUS_LABELS.get(value, HOUSING_STATUS.get(value, value))
    if field == "current_stage_id":
        st = db.session.get(LifecycleStage, value) if value else None
        return st.name_ko if st else str(value)
    if field == "client_id":
        c = db.session.get(Client, value) if value else None
        return c.name if c else str(value)
    if isinstance(value, bool):
        return "예" if value else "아니오"
    if isinstance(value, (list, dict)):
        import json

        return json.dumps(value, ensure_ascii=False)
    return str(value)


def _employee_id(obj, etype):
    if etype == "employee":
        return obj.id
    return getattr(obj, "employee_id", None)


def _label(obj, etype):
    if etype == "employee":
        return obj.name_ko
    if etype == "client":
        return obj.name
    if etype in ("checklist_item", "case", "playbook", "client_note"):
        return obj.title
    if etype == "task":
        return obj.name
    if etype == "law":
        return obj.full_name
    if etype == "deadline":
        from .reloc.rules import RULES_BY_CODE

        r = RULES_BY_CODE.get(obj.rule_code)
        return f"{r.title if r else obj.rule_code} ({obj.due_date})"
    if etype in ("package_send", "package_template"):
        return obj.title
    if etype == "agency":
        return obj.name
    if etype == "person_note":
        return (obj.content or "")[:30]
    if etype in ("housing_req", "housing_preset"):
        return obj.content
    return ""


_registered = False


def register_listeners():
    global _registered
    if _registered:
        return
    _registered = True

    @event.listens_for(Session, "after_flush")
    def after_flush(session, flush_context):  # noqa: ARG001
        if session.info.get("skip_activity_log"):
            return
        info = current_change_info()
        rows = []
        now = datetime.now()

        def add(obj, etype, action, field=None, old=None, new=None, desc=""):
            rows.append(dict(
                created_at=now, user_id=info["user_id"], actor_name=info["actor_name"],
                employee_id=_employee_id(obj, etype), entity_type=etype, entity_id=obj.id,
                action=action, field_name=field, old_value=old, new_value=new,
                source=info["source"], description=desc,
            ))

        for obj in session.new:
            etype = TRACKED.get(type(obj))
            if etype:
                add(obj, etype, "create", desc=f"{ENTITY_LABELS[etype]} 등록: {_label(obj, etype)}")

        for obj in session.dirty:
            etype = TRACKED.get(type(obj))
            if not etype or not session.is_modified(obj, include_collections=False):
                continue
            state = inspect(obj)
            for attr in state.mapper.column_attrs:
                key = attr.key
                if key in IGNORE_FIELDS:
                    continue
                hist = state.attrs[key].history
                if not hist.has_changes():
                    continue
                old = hist.deleted[0] if hist.deleted else None
                new = hist.added[0] if hist.added else None
                if old == new:
                    continue
                o, n = _fmt(key, old), _fmt(key, new)
                label = FIELD_LABELS.get(key, key)
                if key == "status":
                    action = "status_change"
                elif key == "current_stage_id":
                    action = "stage_change"
                elif key == "is_active" and new is False:
                    action = "deactivate"
                else:
                    action = "update"
                add(obj, etype, action, key, o, n,
                    f"{ENTITY_LABELS[etype]} '{_label(obj, etype)}' {label}: {o or '(없음)'} → {n or '(없음)'}")

        for obj in session.deleted:
            etype = TRACKED.get(type(obj))
            if etype:
                add(obj, etype, "delete", desc=f"{ENTITY_LABELS[etype]} 삭제: {_label(obj, etype)}")

        if rows:
            session.connection().execute(ActivityLog.__table__.insert(), rows)


def log_activity(action, description, employee_id=None, entity_type=None, entity_id=None, source=None):
    """이벤트 리스너로 잡히지 않는 작업(로그인, 동기화, 단계 전환 확인 등)을 직접 기록."""
    info = current_change_info()
    db.session.add(ActivityLog(
        user_id=info["user_id"], actor_name=info["actor_name"], employee_id=employee_id,
        entity_type=entity_type, entity_id=entity_id, action=action,
        source=source or info["source"], description=description,
    ))
