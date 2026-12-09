"""① D-day 엔진: 직원별 기한 목록, 확인·처리, 단계 자동 전환, 대시보드 집계."""
from dataclasses import dataclass
from datetime import date, datetime
from typing import Optional

from ..extensions import db
from ..models import RELOC_PHASE_CODES, RELOC_PHASE_LABELS, DeadlineCheck, Employee, Notification
from .rules import ALERT_DAYS, KIND_LABELS, RULES, RULES_BY_CODE, Rule, alert_point, status_color


def phase_index(code):
    return RELOC_PHASE_CODES.index(code) if code in RELOC_PHASE_CODES else 0


@dataclass
class Deadline:
    rule: Rule
    employee: Employee
    base: Optional[date]
    due: Optional[date]
    check: Optional[DeadlineCheck]

    @property
    def code(self):
        return self.rule.code

    @property
    def phase(self):
        return self.rule.phase

    @property
    def missing(self):
        return self.due is None

    @property
    def status(self):
        if self.missing:
            return "missing"
        return self.check.status if self.check else "draft"

    @property
    def done(self):
        return self.status == "done"

    @property
    def days_left(self):
        return (self.due - date.today()).days if self.due else None

    @property
    def color(self):
        return status_color(self.days_left, self.done)

    @property
    def overdue(self):
        return not self.done and self.days_left is not None and self.days_left < 0

    @property
    def opens(self):
        return self.rule.opens(self.base) if (self.rule.opens and self.base) else None

    @property
    def kind_label(self):
        return KIND_LABELS.get(self.rule.kind, self.rule.kind)

    @property
    def alert(self):
        return None if self.done else alert_point(self.days_left)

    @property
    def needs_confirm(self):
        """확인 대기: 초안이고 120일 안에 들어온(또는 지난) 기한"""
        return self.status == "draft" and self.days_left is not None and self.days_left <= max(ALERT_DAYS)


def _check_map(emp_ids):
    if not emp_ids:
        return {}
    rows = DeadlineCheck.query.filter(DeadlineCheck.employee_id.in_(emp_ids)).all()
    return {(c.employee_id, c.rule_code, c.due_date): c for c in rows}


def deadlines_for(emp, checks=None):
    """직원 한 명의 모든 기한 (기준일이 없으면 missing 으로 포함)."""
    if checks is None:
        checks = _check_map([emp.id])
    out = []
    for rule in RULES:
        if not rule.applies(emp):
            continue
        base = getattr(emp, rule.base_field, None)
        due = rule.calc(base, emp) if base else None
        out.append(Deadline(rule, emp, base, due, checks.get((emp.id, rule.code, due)) if due else None))
    return out


def infer_phase(emp):
    """처음 한 번: 기준일로 현재 단계를 추정 (이후에는 확인·처리에 따라 자동 전환)."""
    today = date.today()
    if emp.resignation_date or (emp.planned_departure_date and (emp.planned_departure_date - today).days <= 60):
        return "EXIT"
    if not emp.entry_date or emp.entry_date > today:
        return "PRE"
    if (today - emp.entry_date).days <= 90:
        return "ARRIVAL"
    if emp.move_date and (today - emp.move_date).days <= 30:
        return "SETTLE"
    return "EMPLOY"


def current_phase(emp):
    return emp.reloc_phase if emp.reloc_phase in RELOC_PHASE_CODES else infer_phase(emp)


def phase_label(code):
    return RELOC_PHASE_LABELS.get(code, code)


def open_items(emp, items=None):
    """대시보드가 다루는 기한: 현재 단계와 그 뒤 단계에서 기한이 계산된, 아직 처리하지 않은 것"""
    items = items if items is not None else deadlines_for(emp)
    cur = phase_index(current_phase(emp))
    return sorted([d for d in items if not d.missing and not d.done and phase_index(d.phase) >= cur],
                  key=lambda d: d.due)


def phase_items(emp, phase=None, items=None):
    items = items if items is not None else deadlines_for(emp)
    phase = phase or current_phase(emp)
    return sorted([d for d in items if d.phase == phase],
                  key=lambda d: (d.missing, d.done, d.due or date.max))


def _get_check(emp, rule_code):
    rule = RULES_BY_CODE.get(rule_code)
    if not rule or not rule.applies(emp):
        return None, None
    base = getattr(emp, rule.base_field, None)
    due = rule.calc(base, emp) if base else None
    if not due:
        return rule, None
    chk = DeadlineCheck.query.filter_by(employee_id=emp.id, rule_code=rule_code, due_date=due).first()
    if not chk:
        chk = DeadlineCheck(employee_id=emp.id, rule_code=rule_code, due_date=due, status="draft")
        db.session.add(chk)
    return rule, chk


def set_status(emp, rule_code, status, user):
    """draft → confirmed(근거·날짜 확인) → done(처리 완료). 되돌리기는 draft."""
    rule, chk = _get_check(emp, rule_code)
    if not chk:
        return None
    now = datetime.now()
    if status == "confirmed":
        chk.status, chk.confirmed_by, chk.confirmed_at = "confirmed", user.id, now
    elif status == "done":
        if not chk.confirmed_at:  # 바로 완료해도 확인자 기록은 남긴다
            chk.confirmed_by, chk.confirmed_at = user.id, now
        chk.status, chk.done_by, chk.done_at = "done", user.id, now
    else:
        chk.status, chk.done_by, chk.done_at = "draft", None, None
        chk.confirmed_by = chk.confirmed_at = None
    return chk


def maybe_advance(emp):
    """현재 단계의 (기준일이 있는) 항목을 모두 처리하면 다음 단계로. 재직 → 출국은 출국·퇴사일이 있어야 넘어간다."""
    cur = current_phase(emp)
    items = phase_items(emp, cur)
    real = [d for d in items if not d.missing]
    if not real or not all(d.done for d in real):
        return None
    idx = phase_index(cur)
    if idx >= len(RELOC_PHASE_CODES) - 1:
        return None
    nxt = RELOC_PHASE_CODES[idx + 1]
    if nxt == "EXIT" and not (emp.planned_departure_date or emp.resignation_date):
        return None
    emp.reloc_phase = nxt
    return nxt


# ---------------------------------------------------------------- 대시보드
def board(emps):
    """사람별 한 줄 + 상단 요약 숫자 4개. 가장 급한 사람이 맨 위."""
    checks = _check_map([e.id for e in emps])
    rows, summary = [], {"today": 0, "week": 0, "overdue": 0, "confirm": 0}
    alerts = []
    for e in emps:
        items = deadlines_for(e, checks)
        opens = open_items(e, items)
        cur = current_phase(e)
        visible = [d for d in items if not d.missing and phase_index(d.phase) >= phase_index(cur)]
        flags = {"today": False, "week": False, "overdue": False, "confirm": False}
        for d in opens:
            if d.days_left == 0:
                summary["today"] += 1
                flags["today"] = True
            if 0 <= d.days_left <= 7:
                summary["week"] += 1
                flags["week"] = True
            if d.days_left < 0:
                summary["overdue"] += 1
                flags["overdue"] = True
            if d.needs_confirm:
                summary["confirm"] += 1
                flags["confirm"] = True
            if d.alert or d.days_left <= 0:
                alerts.append(d)
        nxt = opens[0] if opens else None
        rows.append({"emp": e, "phase": cur, "next": nxt, "open": opens, "items": visible, "flags": flags,
                     "cur_total": len([d for d in phase_items(e, cur, items) if not d.missing]),
                     "cur_done": len([d for d in phase_items(e, cur, items) if d.done])})
    rows.sort(key=lambda r: (r["next"] is None, r["next"].due if r["next"] else date.max, r["emp"].name_ko))
    alerts.sort(key=lambda d: d.due)
    return rows, summary, alerts


def today_text(alerts):
    """매일 아침 '오늘 처리할 기한' 목록 (메일·메신저에 붙여 넣기용)"""
    lines = [f"[오늘 처리할 기한] {date.today().isoformat()}"]
    for d in alerts:
        dd = d.days_left
        tag = "지연 %d일" % -dd if dd < 0 else ("오늘 마감" if dd == 0 else f"D-{dd}")
        lines.append(f"- {d.employee.name_ko} · {d.rule.title} · {d.due.isoformat()} ({tag}) · 근거: {d.rule.basis}")
    if len(lines) == 1:
        lines.append("- 오늘 알릴 기한이 없습니다.")
    return "\n".join(lines)


def generate_alerts(alerts):
    """120·60·30·7일 전, 당일, 지연 기한을 상단 종 알림으로 (같은 알림은 한 번만)."""
    made = 0
    for d in alerts:
        dd = d.days_left
        if d.done or dd is None:
            continue
        stage = "overdue" if dd < 0 else f"d{dd}"  # 지연 알림은 처음 지연됐을 때 한 번
        label = f"지연 {-dd}일" if dd < 0 else ("오늘 마감" if dd == 0 else f"D-{dd}")
        key = f"dl:{d.employee.id}:{d.code}:{d.due.isoformat()}:{stage}"
        if Notification.query.filter_by(dedupe_key=key).first():
            continue
        db.session.add(Notification(kind="deadline", title=f"{d.employee.name_ko} · {d.rule.title} {label}",
                                    body=f"기한 {d.due.isoformat()} · 근거: {d.rule.basis}",
                                    link=f"/reloc/?emp={d.employee.id}", ref_type="deadline",
                                    ref_id=d.employee.id, dedupe_key=key))
        made += 1
    return made
