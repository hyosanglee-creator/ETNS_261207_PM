"""Inbound(국내 외국인 임직원) / Outbound(해외 파견 한국인 임직원) 구분.

관리자는 화면 왼쪽 위에서 모드를 바꾸고, 선택한 모드는 세션에 저장된다.
웹 요청 안에서 실행되는 직원·단계·체크리스트·업무·상황·문의·이력 조회는
아래 register_direction_filter() 가 자동으로 현재 모드의 데이터만 보이게 거른다.
(시드·스케줄러·CLI 처럼 요청 밖에서 실행되는 코드는 거르지 않는다.)
특정 조회에서 거르지 않으려면 .execution_options(all_directions=True) 를 붙인다.
"""
from flask import has_request_context, session

DIRECTIONS = {
    "inbound": {
        "code": "inbound", "label": "Inbound", "title": "국내 외국인 임직원", "icon": "bi-box-arrow-in-down-right",
        "people": "외국인 임직원", "group_by": "고객사",
        "fields": {"nationality": "국적", "country": "근무 국가", "visa_type": "비자 종류", "visa_expiry": "비자 만료일",
                   "entry_date": "입국일", "contract_end": "계약 만료일", "resignation_date": "퇴사(예정)일",
                   "address": "체류지"},
    },
    "outbound": {
        "code": "outbound", "label": "Outbound", "title": "해외 파견 임직원", "icon": "bi-box-arrow-up-right",
        "people": "해외 파견 임직원", "group_by": "파견 국가 · 고객사",
        "fields": {"nationality": "국적", "country": "파견 국가", "visa_type": "현지 비자(체류허가)",
                   "visa_expiry": "현지 비자 만료일", "entry_date": "출국일(파견 시작)", "contract_end": "파견 종료 예정일",
                   "resignation_date": "귀임(예정)일", "address": "현지 주소"},
    },
}
DEFAULT_DIRECTION = "inbound"


def current_direction():
    """현재 요청의 모드. 요청 밖이면 None (거르지 않음)"""
    if not has_request_context():
        return None
    d = session.get("direction")
    return d if d in DIRECTIONS else DEFAULT_DIRECTION


def direction_info(d=None):
    return DIRECTIONS.get(d or current_direction() or DEFAULT_DIRECTION, DIRECTIONS[DEFAULT_DIRECTION])


_registered = False


def register_direction_filter():
    global _registered
    if _registered:
        return
    _registered = True

    from sqlalchemy import event, or_, select
    from sqlalchemy.orm import Session, with_loader_criteria

    from .models import (
        ActivityLog, ChecklistItem, ChecklistTemplate, Document, Employee, Inquiry, LifecycleStage, Situation, Task,
    )

    @event.listens_for(Session, "do_orm_execute")
    def _filter_by_direction(state):
        if not state.is_select or state.execution_options.get("all_directions"):
            return
        d = current_direction()
        if d is None:
            return
        emp_ids = select(Employee.id).where(Employee.direction == d).scalar_subquery()
        stage_ids = select(LifecycleStage.id).where(LifecycleStage.direction == d).scalar_subquery()
        opts = dict(include_aliases=True, propagate_to_loaders=False)
        state.statement = state.statement.options(
            with_loader_criteria(Employee, lambda cls: cls.direction == d, **opts),
            with_loader_criteria(LifecycleStage, lambda cls: cls.direction == d, **opts),
            with_loader_criteria(ChecklistTemplate, lambda cls: cls.stage_id.in_(stage_ids), **opts),
            with_loader_criteria(ChecklistItem, lambda cls: cls.employee_id.in_(emp_ids), **opts),
            with_loader_criteria(Task, lambda cls: cls.employee_id.in_(emp_ids), **opts),
            with_loader_criteria(Situation, lambda cls: cls.employee_id.in_(emp_ids), **opts),
            with_loader_criteria(Inquiry, lambda cls: cls.employee_id.in_(emp_ids), **opts),
            with_loader_criteria(Document, lambda cls: cls.employee_id.in_(emp_ids), **opts),
            with_loader_criteria(ActivityLog, lambda cls: or_(cls.employee_id.is_(None), cls.employee_id.in_(emp_ids)),
                                 **opts),
        )
