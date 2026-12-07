"""업무 로직: 체크리스트 생성·기한 계산, 체크리스트↔간트 연동, 단계 전환, 직원 등록, 사례 유사도, 법령 영향 분석."""
import re
from datetime import date, timedelta

from sqlalchemy import or_, text

from .extensions import db
from .listeners import log_activity
from .models import (
    VISA_LEAD_DAYS, Case, ChecklistItem, ChecklistTemplate, Employee, Law, LifecycleStage, Playbook, Situation, Task, User,
)


# ================================================================ 체크리스트 / 간트
def calc_due(employee: Employee, template: ChecklistTemplate):
    """템플릿 기준일 + offset 으로 기한 계산. 기준일이 없으면 단계 시작일로 대체."""
    base = employee.base_date(template.base_date_type or "stage_start")
    missing = False
    if base is None:
        base = employee.stage_started_on or date.today()
        missing = template.base_date_type != "stage_start"
    offset = template.offset_days or 0
    if template.base_date_type == "visa_expiry" and not missing:
        offset = min(offset, -VISA_LEAD_DAYS)  # 비자 업무는 만료 최소 33일 전까지
    return base + timedelta(days=offset), missing


def notify(kind, title, body=None, link=None, ref_type=None, ref_id=None):
    """관리자 알림 생성 (종 아이콘 목록 + 팝업)."""
    from .models import Notification

    db.session.add(Notification(kind=kind, title=title[:200], body=body, link=link, ref_type=ref_type, ref_id=ref_id))


def _templates_for(stage, employee):
    result = []
    for t in stage.templates:
        if not t.is_active:
            continue
        if t.visa_filter and employee.visa_type not in t.visa_filter:
            continue
        result.append(t)
    return result


def generate_checklist(employee: Employee, stage: LifecycleStage):
    """해당 단계 템플릿으로 체크리스트 + 연결 간트 업무 생성 (이미 있으면 건너뜀)."""
    existing = {i.template_id for i in employee.checklist_items if i.template_id}
    created = []
    prev_task = None
    for tpl in _templates_for(stage, employee):
        if tpl.id in existing:
            continue
        due, missing = calc_due(employee, tpl)
        item = ChecklistItem(
            employee=employee, template_id=tpl.id, stage_id=stage.id, title=tpl.title,
            description=tpl.description, status="pending", due_date=due,
            assignee_id=employee.manager_id, required_docs=list(tpl.required_docs or []),
            law_id=tpl.law_id, guide_url=tpl.guide_url, base_date_missing=missing,
        )
        db.session.add(item)
        duration = max(1, tpl.duration_days or 7)
        task = Task(
            employee=employee, stage_id=stage.id, name=tpl.title, start_date=due - timedelta(days=duration - 1),
            end_date=due, progress=0, assignee_id=employee.manager_id, checklist_item=item,
            depends_on=prev_task if prev_task and prev_task.end_date <= due - timedelta(days=duration - 1) else None,
        )
        db.session.add(task)
        prev_task = task
        created.append(item)
    return created


def set_item_status(item: ChecklistItem, status: str):
    """체크리스트 상태 변경 → 연결 업무 진행률 동기화."""
    if status not in ("pending", "in_progress", "done", "overdue"):
        raise ValueError("잘못된 상태")
    item.status = status
    item.completed_at = date.today() if status == "done" else None
    task = item.task
    if task:
        if status == "done" and task.progress != 100:
            task.progress = 100
            task.status = "done"
        elif status != "done" and task.progress >= 100:
            task.progress = 50
            task.status = "in_progress"
        elif status == "in_progress" and task.progress == 0:
            task.progress = 10
            task.status = "in_progress"


def update_task(task: Task, start=None, end=None, progress=None):
    """간트 업무 변경 → 연결 체크리스트 기한·상태 동기화."""
    if start:
        task.start_date = start
    if end:
        task.end_date = end
    if task.end_date < task.start_date:
        raise ValueError("종료일이 시작일보다 빠릅니다.")
    if progress is not None:
        task.progress = max(0, min(100, int(progress)))
    task.status = "done" if task.progress >= 100 else ("in_progress" if task.progress > 0 else "pending")
    item = task.checklist_item
    if item:
        if item.due_date != task.end_date:
            item.due_date = task.end_date
        if task.progress >= 100 and item.status != "done":
            item.status = "done"
            item.completed_at = date.today()
        elif task.progress < 100 and item.status == "done":
            item.status = "in_progress"
            item.completed_at = None
        elif 0 < task.progress < 100 and item.status == "pending":
            item.status = "in_progress"
    if task.status != "done" and task.end_date < date.today():
        task.status = "overdue"


def refresh_overdue():
    """기한이 지났는데 완료되지 않은 항목을 '지연'으로 갱신 (스케줄러 + 대시보드 조회 시)."""
    from .utils import change_context

    today = date.today()
    with change_context("system", "system"):
        items = ChecklistItem.query.filter(
            ChecklistItem.due_date < today, ChecklistItem.status.in_(["pending", "in_progress"])
        ).all()
        for i in items:
            i.status = "overdue"
        # 기한이 미뤄져 더 이상 지연이 아니면 원래 상태로 되돌림
        for i in ChecklistItem.query.filter(ChecklistItem.due_date >= today, ChecklistItem.status == "overdue").all():
            i.status = "in_progress" if (i.task and i.task.progress > 0) else "pending"
        for t in Task.query.filter(Task.end_date < today, Task.progress < 100, Task.status != "overdue").all():
            t.status = "overdue"
        if db.session.dirty:
            db.session.commit()
    return len(items)


def stage_items(employee, stage_id=None):
    sid = stage_id or employee.current_stage_id
    return [i for i in employee.checklist_items if i.stage_id == sid and i.situation_id is None]


def stage_progress(employee, stage_id=None):
    items = stage_items(employee, stage_id)
    if not items:
        return 0, 0, 0
    done = sum(1 for i in items if i.status == "done")
    return round(done * 100 / len(items)), done, len(items)


def is_stage_complete(employee):
    items = stage_items(employee)
    return bool(items) and all(i.status == "done" for i in items)


def next_stage(stage, direction=None):
    """같은 방향(Inbound/Outbound) 안에서 다음 단계. stage 가 없으면 첫 단계"""
    d = stage.direction if stage else (direction or "inbound")
    q = LifecycleStage.query.filter(LifecycleStage.is_active.is_(True), LifecycleStage.direction == d)
    if stage:
        q = q.filter(LifecycleStage.order_no > stage.order_no)
    return q.order_by(LifecycleStage.order_no).execution_options(all_directions=True).first()


def change_stage(employee: Employee, stage: LifecycleStage):
    old = employee.stage
    employee.current_stage_id = stage.id
    employee.stage = stage
    employee.stage_started_on = date.today()
    db.session.flush()
    created = generate_checklist(employee, stage)
    log_activity("stage_change", f"{employee.name_ko}: 단계 전환 {old.name_ko if old else '-'} → {stage.name_ko} "
                 f"(체크리스트 {len(created)}건 생성)", employee_id=employee.id, entity_type="employee",
                 entity_id=employee.id)
    return created


# ================================================================ 직원 등록
def create_employee(data: dict) -> Employee:
    emp = Employee(**data)
    emp.direction = emp.direction or "inbound"
    first = next_stage(None, emp.direction)
    if not emp.current_stage_id:
        emp.current_stage_id = first.id
    emp.stage_started_on = date.today()
    db.session.add(emp)
    db.session.flush()
    emp.stage = db.session.get(LifecycleStage, emp.current_stage_id)
    user = User(login_id=emp.emp_no.lower(), role="employee", employee_id=emp.id, name=emp.name_ko,
                language="en" if emp.language != "ko" else "ko")
    user.set_password("1234")
    db.session.add(user)
    generate_checklist(emp, emp.stage)
    return emp


def next_emp_no():
    last = Employee.query.order_by(Employee.id.desc()).first()
    n = (last.id if last else 0) + 1
    while Employee.query.filter_by(emp_no=f"EMP{n:03d}").first():
        n += 1
    return f"EMP{n:03d}"


# ================================================================ 사례 검색·유사도
def _tokens(q):
    return [t for t in re.split(r"[\s,]+", q or "") if len(t) >= 2]


def fts_case_ids(q):
    """SQLite FTS5 전문 검색. 사용할 수 없으면 None 을 돌려 LIKE 검색으로 대체."""
    toks = _tokens(q)
    if not toks or db.engine.dialect.name != "sqlite":
        return None
    match = " OR ".join('"' + t.replace('"', "") + '"*' for t in toks)
    try:
        rows = db.session.execute(text("SELECT rowid FROM cases_fts WHERE cases_fts MATCH :m"), {"m": match}).fetchall()
        return {r[0] for r in rows}
    except Exception:  # noqa: BLE001
        db.session.rollback()
        return None


def case_score(case: Case, situation_type=None, visa=None, nationality=None, q=None):
    score, matched = 0, []
    if situation_type and case.situation_type == situation_type:
        score += 40
        matched.append("상황 유형")
    if visa and case.visa_type == visa:
        score += 25
        matched.append("비자")
    if nationality and case.nationality == nationality:
        score += 15
        matched.append("국적")
    toks = _tokens(q)
    if toks:
        blob = " ".join(filter(None, [case.title, case.description, case.response, case.result,
                                      " ".join(case.tags or [])])).lower()
        hits = sum(1 for t in toks if t.lower() in blob)
        if hits:
            score += min(20, hits * 5)
            matched.append(f"키워드 {hits}")
    return score, matched


def search_cases(q=None, situation_type=None, visa=None, nationality=None, outcome=None,
                 strict_filter=True, limit=None, exclude_id=None):
    """키워드(FTS5) + 필터 후 유사도 점수 순 정렬. strict_filter=False 면 필터를 점수에만 반영."""
    query = Case.query
    if exclude_id:
        query = query.filter(Case.id != exclude_id)
    if strict_filter:
        if situation_type:
            query = query.filter(Case.situation_type == situation_type)
        if visa:
            query = query.filter(Case.visa_type == visa)
        if nationality:
            query = query.filter(Case.nationality == nationality)
    if outcome:
        query = query.filter(Case.outcome == outcome)
    if q and strict_filter:
        ids = fts_case_ids(q)
        if ids is None:
            like = f"%{q}%"
            query = query.filter(or_(Case.title.ilike(like), Case.description.ilike(like),
                                     Case.response.ilike(like), Case.result.ilike(like)))
        else:
            query = query.filter(Case.id.in_(ids or [-1]))
    results = []
    for c in query.all():
        s, m = case_score(c, situation_type, visa, nationality, q)
        results.append((c, s, m))
    results.sort(key=lambda r: (r[1], r[0].occurred_on or date.min), reverse=True)
    if not strict_filter:
        results = [r for r in results if r[1] > 0]
    return results[:limit] if limit else results


# ================================================================ 법령 영향 분석
def find_affected_by_law(law: Law):
    """법령 개정 시 영향받는 체크리스트 템플릿·플레이북 찾기."""
    tpls = set(ChecklistTemplate.query.filter_by(law_id=law.id).all())
    stages = law.affected_stages or []
    if stages:
        for t in ChecklistTemplate.query.join(LifecycleStage).filter(LifecycleStage.code.in_(stages)).all():
            if t.law_id == law.id or (law.affected_visas and t.visa_filter and
                                      set(t.visa_filter) & set(law.affected_visas)):
                tpls.add(t)
    pbs = {p for p in Playbook.query.all() if law in p.laws}
    return sorted(tpls, key=lambda t: t.id), sorted(pbs, key=lambda p: p.id)


def mark_review_for_law(law: Law):
    tpls, pbs = find_affected_by_law(law)
    for t in tpls:
        t.needs_review = True
    for p in pbs:
        p.needs_review = True
    log_activity("law_amended", f"법령 개정 반영: {law.full_name} → 템플릿 {len(tpls)}건, 플레이북 {len(pbs)}건 검토 필요",
                 entity_type="law", entity_id=law.id)
    return tpls, pbs


def laws_for_situation(situation_type, visa):
    pb = Playbook.query.filter_by(situation_type=situation_type).first()
    laws = list(pb.laws) if pb else []
    for law in Law.query.all():
        if law in laws:
            continue
        if visa and visa in (law.affected_visas or []) and situation_type in (law.affected_stages or []):
            laws.append(law)
    laws.sort(key=lambda l: l.amended_on or l.enforced_on or date.min, reverse=True)
    return laws


# ================================================================ 플레이북 적용
def apply_playbook(situation: Situation):
    """플레이북 단계를 체크리스트 + 간트 업무(선행 관계 포함)로 일괄 등록."""
    pb = situation.playbook
    emp = situation.employee
    if not pb:
        return []
    base = situation.occurred_on or date.today()
    created, prev = [], None
    for step in sorted(pb.steps or [], key=lambda s: s.get("order", 0)):
        duration = max(1, int(step.get("duration_days", 3)))
        start = base + timedelta(days=int(step.get("offset_days", 0)))
        end = start + timedelta(days=duration - 1)
        if prev and start <= prev.end_date:
            start = prev.end_date + timedelta(days=1)
            end = start + timedelta(days=duration - 1)
        item = ChecklistItem(
            employee=emp, stage_id=emp.current_stage_id, situation_id=situation.id,
            title=f"[{pb.title}] {step.get('title')}", description=step.get("description"),
            status="pending", due_date=end, assignee_id=emp.manager_id,
            required_docs=step.get("docs") or [], law_id=pb.laws[0].id if pb.laws else None,
        )
        db.session.add(item)
        task = Task(employee=emp, stage_id=emp.current_stage_id, name=item.title, start_date=start,
                    end_date=end, progress=0, assignee_id=emp.manager_id, checklist_item=item, depends_on=prev)
        db.session.add(task)
        prev = task
        created.append(item)
    situation.status = "in_progress"
    return created


# ================================================================ 6개월(반기)·키워드 분류
SITUATION_KEYWORDS = {
    "VISA_EXPIRY": "비자만료", "STATUS_CHANGE": "체류자격변경", "ABSCOND": "이탈", "INDUSTRIAL_ACCIDENT": "산재",
    "CONTRACT_TERMINATION": "계약해지", "FAMILY_INVITATION": "가족초청", "WORKPLACE_CHANGE": "근무처변경",
}


def half_key(d):
    return (d.year, 1 if d.month <= 6 else 2)


def half_label(key):
    year, half = key
    return f"{year}년 {'상반기' if half == 1 else '하반기'}", ("1월 ~ 6월" if half == 1 else "7월 ~ 12월")


def group_by_half(items, date_fn, recent_years=3):
    """항목을 6개월(반기) 단위로 묶는다. 오래된 항목(recent_years 이전)은 '그 이전'으로 모은다.
    반환: [{key, label, range, items, current}] 최신순"""
    today = date.today()
    cutoff = (today.year - recent_years, 1 if today.month <= 6 else 2)
    groups, older, undated = {}, [], []
    for it in items:
        d = date_fn(it)
        if not d:
            undated.append(it)
            continue
        k = half_key(d)
        (older if k < cutoff else groups.setdefault(k, [])).append(it)
    out = []
    for k in sorted(groups, reverse=True):
        label, rng = half_label(k)
        out.append({"key": f"{k[0]}-H{k[1]}", "label": label, "range": rng, "items": groups[k],
                    "current": k == half_key(today)})
    if older:
        out.append({"key": "older", "label": f"{cutoff[0]}년 이전", "range": "오래된 항목", "items": older, "current": False})
    if undated:
        out.append({"key": "none", "label": "날짜 없음", "range": "", "items": undated, "current": False})
    return out


def case_keywords(case):
    kws = []
    base = SITUATION_KEYWORDS.get(case.situation_type)
    if base:
        kws.append(base)
    for t in case.tags or []:
        if t and t not in kws:
            kws.append(t)
    return kws


def law_keywords(law):
    return list(law.keywords or []) or [law.name]


def group_by_keyword(items, kw_fn, min_count=1):
    """키워드별로 묶는다 (한 항목이 여러 키워드에 들어갈 수 있음). 반환: [(키워드, [항목])] 많은 순"""
    groups = {}
    for it in items:
        for k in kw_fn(it):
            groups.setdefault(k, []).append(it)
    rows = [(k, v) for k, v in groups.items() if len(v) >= min_count]
    rows.sort(key=lambda kv: (-len(kv[1]), kv[0]))
    return rows


# ================================================================ 할 일 ↔ 최근 법령 개정·사례 변경 연결
CHANGE_WINDOW_DAYS = 183  # 최근 6개월


def _norm(s):
    return re.sub(r"[\s·()\[\]/,.-]", "", s or "")


def recent_changes(user_id=None):
    """최근 6개월 법령 개정·새 사례·수정 사례 목록 (키워드 포함)"""
    from datetime import datetime as _dt

    from .models import Notification, NotificationRead

    cut = date.today() - timedelta(days=CHANGE_WINDOW_DAYS)
    unread = set()
    if user_id:
        read = db.session.query(NotificationRead.notification_id).filter(NotificationRead.user_id == user_id)
        unread = {(n.ref_type, n.ref_id) for n in Notification.query.filter(~Notification.id.in_(read))}
    out = []
    for law in Law.query.filter(Law.amended_on >= cut).all():
        out.append({"key": f"law-{law.id}", "type": "law", "id": law.id, "law_id": law.id, "label": "법령 개정",
                    "title": law.full_name, "summary": law.deadline_rule or law.summary, "date": law.amended_on.isoformat(),
                    "keywords": law_keywords(law), "url": f"/laws/{law.id}", "new": ("law", law.id) in unread})
    cut_dt = _dt.combine(cut, _dt.min.time())
    for c in Case.query.filter(or_(Case.created_at >= cut_dt, Case.updated_at >= cut_dt)).all():
        is_new = c.created_at >= cut_dt
        if not is_new and (c.updated_at - c.created_at) < timedelta(days=1):
            continue  # 실제로 수정된 사례만
        out.append({"key": f"case-{c.id}", "type": "case", "id": c.id, "law_ids": [l.id for l in c.laws],
                    "label": "새 사례" if is_new else "사례 수정", "title": c.title, "summary": c.result,
                    "date": (c.created_at if is_new else c.updated_at).date().isoformat(),
                    "keywords": case_keywords(c), "url": f"/cases/{c.id}", "new": ("case", c.id) in unread})
    out.sort(key=lambda x: x["date"], reverse=True)
    return out


def item_keywords(item):
    kws = []
    if item.law:
        kws += law_keywords(item.law)
    if item.situation:
        k = SITUATION_KEYWORDS.get(item.situation.situation_type)
        if k:
            kws.append(k)
    if item.is_visa_related:
        kws += ["비자", "비자만료"]
    return kws


def match_changes(item, changes):
    """할 일과 같은 키워드(또는 같은 법령)를 가진 최근 변경 → [(변경, 일치 키워드)]"""
    title = _norm(item.title) + _norm(item.description)
    own = {_norm(k) for k in item_keywords(item)}
    result = []
    for ch in changes:
        hit = None
        if item.law_id and (ch.get("law_id") == item.law_id or item.law_id in ch.get("law_ids", [])):
            hit = item.law.full_name if item.law else "관련 법령"
        else:
            for k in ch["keywords"]:
                nk = _norm(k)
                if len(nk) >= 2 and (nk in own or nk in title):
                    hit = k
                    break
        if hit:
            result.append({"key": ch["key"], "hit": hit})
    return result
