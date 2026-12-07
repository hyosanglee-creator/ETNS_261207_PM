"""관리자: 대시보드, 조직원 관리, CSV 가져오기·내보내기, 이력 검색, 문의 관리."""
import csv
import io
import re
from datetime import date, datetime, timedelta

from flask import Blueprint, Response, abort, flash, jsonify, redirect, render_template, request, session, url_for
from flask_login import current_user
from sqlalchemy import func, or_

from ..extensions import db
from ..listeners import log_activity
from ..models import (
    CHAT_TYPES, PRIORITY_ORDER, VISA_LEAD_DAYS, VISA_TYPES, ActivityLog, Client, ChecklistItem, ChecklistTemplate, Document, Employee, Inquiry, Law, LifecycleStage,
    Playbook, Situation, Task, User,
)
from ..services import (
    create_employee, is_stage_complete, next_emp_no, next_stage, refresh_overdue, stage_progress,
)
from ..utils import admin_required, parse_date

bp = Blueprint("admin", __name__, url_prefix="/admin")

EMP_FIELDS = ["emp_no", "name_ko", "name_en", "nationality", "department", "position", "hire_date", "entry_date",
              "visa_type", "visa_expiry", "contract_end", "resignation_date", "address", "phone", "email", "language", "chat_type", "chat_id", "country"]
DATE_FIELDS = {"hire_date", "entry_date", "visa_expiry", "contract_end", "resignation_date"}
REQUIRED = {"name_ko": "이름", "nationality": "국적", "visa_type": "비자", "hire_date": "입사일", "visa_expiry": "비자 만료일"}
CSV_HEADERS = ["사번", "이름(한글)", "이름(영문)", "국적", "부서", "직급", "입사일", "입국일", "비자", "비자만료일",
               "계약만료일", "퇴사일", "체류지", "전화", "이메일", "언어", "단계코드", "담당자ID", "고객사", "근무국가"]


def managers():
    return User.query.filter_by(role="admin").filter(User.is_active_flag.is_(True)).order_by(User.id).all()


# ================================================================ 대시보드 (직원별 생애주기 통합)
def _open_items(emp):
    """지금 처리할 항목: 현재 단계 + 진행 중인 상황 대응 항목 (미완료)"""
    return [i for i in emp.checklist_items if i.status != "done"
            and (i.stage_id == emp.current_stage_id or i.situation_id)]


def _emp_summary(emp):
    items = _open_items(emp)
    pct, done, total = stage_progress(emp)
    return {
        "open": len(items),
        "urgent": sum(1 for i in items if i.priority_level == "urgent"),
        "overdue": sum(1 for i in items if i.display_status == "overdue"),
        "pct": pct, "done": done, "total": total,
        "next": min(items, key=lambda i: (PRIORITY_ORDER.get(i.priority_level, 3), i.due_date or date.max), default=None),
    }


def _sort_items(items):
    return sorted(items, key=lambda i: (i.status == "done", PRIORITY_ORDER.get(i.priority_level, 3),
                                        i.due_date or date.max))


def journey_context(emp, stage_id=None, changes=None):
    stages = LifecycleStage.query.filter_by(is_active=True).order_by(LifecycleStage.order_no).all()
    view_stage = next((s for s in stages if s.id == stage_id), None) or emp.stage or (stages[0] if stages else None)
    stage_stats = {s.id: stage_progress(emp, s.id) for s in stages}
    items = [i for i in emp.checklist_items if i.stage_id == (view_stage.id if view_stage else None) and not i.situation_id]
    is_current = view_stage is not None and view_stage.id == emp.current_stage_id
    situation_items = [i for i in emp.checklist_items if i.situation_id and (i.status != "done" or i.situation.status != "closed")] if is_current else []
    all_items = _sort_items(items + situation_items)
    item_ids = {i.id for i in all_items}
    tasks = [t for t in emp.tasks if t.checklist_item_id in item_ids
             or (t.checklist_item_id is None and view_stage and t.stage_id == view_stage.id)]
    tasks.sort(key=lambda t: (t.start_date, t.id))
    from ..services import match_changes, recent_changes

    if changes is None:
        changes = recent_changes(current_user.id if current_user.is_authenticated else None)
    item_changes = {i.id: match_changes(i, changes) for i in all_items}
    used = {m["key"] for ms in item_changes.values() for m in ms}
    changes_map = {c["key"]: c for c in changes if c["key"] in used}
    item_new = {iid: any(changes_map[m["key"]]["new"] for m in ms) for iid, ms in item_changes.items()}
    gantt = [{
        "id": t.id, "name": re.sub(r"^\[[^\]]*\]\s*", "", t.name), "start": t.start_date.isoformat(),
        "end": t.end_date.isoformat(), "progress": t.progress, "done": t.display_status == "done",
        "dep": t.depends_on_id, "priority": t.checklist_item.priority_level if t.checklist_item else None,
        "changes": item_changes.get(t.checklist_item_id, []),
    } for t in tasks]
    visa_days = emp.visa_dday
    return {
        "emp": emp, "stages": stages, "view_stage": view_stage, "is_current": is_current, "stage_stats": stage_stats,
        "items": all_items, "gantt": gantt, "item_changes": item_changes, "changes_map": changes_map, "item_new": item_new, "summary": _emp_summary(emp), "visa_days": visa_days,
        "visa_deadline": emp.visa_expiry - timedelta(days=VISA_LEAD_DAYS) if emp.visa_expiry else None,
        "stage_complete": is_stage_complete(emp), "next_st": next_stage(emp.stage),
        "open_situations": [s for s in Situation.query.filter_by(employee_id=emp.id).all() if s.status != "closed"],
    }


@bp.route("/dashboard")
@admin_required
def dashboard():
    refresh_overdue()
    mine_count = Employee.query.filter_by(is_active=True, manager_id=current_user.id).count()
    scope = request.args.get("scope") or ("mine" if mine_count else "all")
    q = Employee.query.filter_by(is_active=True)
    if scope == "mine":
        q = q.filter_by(manager_id=current_user.id)
    client_f = request.args.get("client", "")
    if client_f == "none":
        q = q.filter(Employee.client_id.is_(None))
    elif client_f.isdigit():
        q = q.filter(Employee.client_id == int(client_f))
    emps = q.order_by(Employee.name_ko).all()
    stages = LifecycleStage.query.filter_by(is_active=True).order_by(LifecycleStage.order_no).all()
    summaries = {e.id: _emp_summary(e) for e in emps}
    # 고객사(대분류) -> 소속 직원
    groups = [(country, [(c, sorted(members, key=lambda e: (-summaries[e.id]["urgent"], -summaries[e.id]["overdue"],
                                                             e.name_ko)))
                         for c, members in cgroups])
              for country, cgroups in country_client_groups(emps)]
    selected = request.args.get("emp", type=int)
    if selected not in summaries:
        ranked = sorted(emps, key=lambda e: (-summaries[e.id]["urgent"], -summaries[e.id]["overdue"], e.name_ko))
        selected = ranked[0].id if ranked else None
    kpi = {
        "people": len(emps),
        "urgent": sum(v["urgent"] for v in summaries.values()),
        "overdue": sum(v["overdue"] for v in summaries.values()),
        "visa": sum(1 for e in emps if e.visa_dday is not None and e.visa_dday <= VISA_LEAD_DAYS),
    }
    view = request.args.get("view") if request.args.get("view") in ("board", "tasks", "people") else (
        "people" if request.args.get("emp") else "board")
    flt = request.args.get("f", "")
    inbox = _task_inbox(emps, flt) if view == "tasks" else None
    board, pkpi = _people_board(emps, stages, summaries, flt) if view == "board" else (None, None)
    kpi["open"] = sum(v["open"] for v in summaries.values())
    all_open = [i for e in emps for i in _open_items(e)]
    kpi["week"] = sum(1 for i in all_open if i.days_left is not None and 0 <= i.days_left <= 7)
    kpi["visa_tasks"] = sum(1 for i in all_open if i.is_visa_related)
    journeys = {}
    if view == "people":
        # 고객사(대분류) 안에 소속 직원 대시보드를 모두 펼쳐 보여 준다
        from ..services import recent_changes

        changes = recent_changes(current_user.id)
        stage_q = request.args.get("stage", type=int)
        for _, cgroups in groups:
            for e in (e for _, members in cgroups for e in members):
                journeys[e.id] = journey_context(e, stage_q if e.id == request.args.get("emp", type=int) else None,
                                                 changes)
    ctx = {}
    board_groups = None
    if board is not None:
        order = {r["emp"].id: n for n, r in enumerate(board)}
        by_id = {r["emp"].id: r for r in board}
        board_groups = [(country, [(c, sorted((by_id[e.id] for e in members), key=lambda r: order[r["emp"].id]))
                                   for c, members in cgroups])
                        for country, cgroups in country_client_groups([r["emp"] for r in board])]
    return render_template("admin/dashboard.html", groups=groups, summaries=summaries,
                           selected=selected, scope=scope, mine_count=mine_count, kpi=kpi, j=ctx, view=view,
                           flt=flt, inbox=inbox, board=board, board_groups=board_groups, pkpi=pkpi, stages=stages,
                           journeys=journeys,
                           clients=Client.query.filter_by(is_active=True).order_by(Client.name).all(), client_f=client_f)


def country_client_groups(emps):
    """[(파견 국가, [(고객사, 직원들)])]. Inbound 는 국가 구분 없이 [(None, 고객사 묶음)]"""
    from ..direction import current_direction

    if current_direction() != "outbound":
        return [(None, client_groups(emps))] if emps else []
    by_country = {}
    for e in emps:
        by_country.setdefault(e.country or "", []).append(e)
    return [(country or "국가 미지정", client_groups(members))
            for country, members in sorted(by_country.items(), key=lambda kv: (kv[0] == "", kv[0]))]


def client_groups(emps):
    """직원 목록을 고객사별로 묶는다: 필수·중요 표시가 있는 고객사 먼저, 미지정은 맨 뒤"""
    buckets = {}
    for e in emps:
        buckets.setdefault(e.client_id, (e.client, []))[1].append(e)
    rank = {"critical": 0, "high": 1}
    return sorted(buckets.values(), key=lambda g: (g[0] is None, rank.get(g[0].alert_level, 2) if g[0] else 3,
                                                   g[0].name if g[0] else ""))


def _people_board(emps, stages, summaries, flt=""):
    """직원별 대시보드: 한 사람당 가로 카드(이름 + 생애주기 단계 막대)"""
    rows = []
    for e in emps:
        sm = summaries[e.id]
        week = sum(1 for i in _open_items(e) if i.days_left is not None and 0 <= i.days_left <= 7)
        visa_soon = e.visa_dday is not None and e.visa_dday <= VISA_LEAD_DAYS
        rows.append({"emp": e, "sm": sm, "week": week, "visa_soon": visa_soon,
                     "stats": {s.id: stage_progress(e, s.id) for s in stages}})
    pkpi = {
        "all": len(rows),
        "urgent": sum(1 for r in rows if r["sm"]["urgent"]),
        "overdue": sum(1 for r in rows if r["sm"]["overdue"]),
        "week": sum(1 for r in rows if r["week"]),
        "visa": sum(1 for r in rows if r["visa_soon"]),
    }
    if flt == "urgent":
        rows = [r for r in rows if r["sm"]["urgent"]]
    elif flt == "overdue":
        rows = [r for r in rows if r["sm"]["overdue"]]
    elif flt == "week":
        rows = [r for r in rows if r["week"]]
    elif flt == "visa":
        rows = [r for r in rows if r["visa_soon"]]
    rows.sort(key=lambda r: (-r["sm"]["overdue"], -r["sm"]["urgent"],
                             r["emp"].visa_dday if r["emp"].visa_dday is not None else 9999, r["emp"].name_ko))
    return rows, pkpi


def _task_inbox(emps, flt=""):
    """할 일 모아보기: 담당 직원들의 미완료 업무를 긴급도 묶음으로"""
    from ..services import match_changes, recent_changes

    items = [i for e in emps for i in _open_items(e)]
    if flt == "urgent":
        items = [i for i in items if i.priority_level == "urgent"]
    elif flt == "overdue":
        items = [i for i in items if i.display_status == "overdue"]
    elif flt == "visa":
        items = [i for i in items if i.is_visa_related]
    elif flt == "week":
        items = [i for i in items if i.days_left is not None and 0 <= i.days_left <= 7]
    items = _sort_items(items)
    changes = recent_changes(current_user.id)
    item_changes = {i.id: match_changes(i, changes) for i in items}
    used = {m["key"] for ms in item_changes.values() for m in ms}
    buckets = [("overdue", "기한 지남", []), ("urgent", "긴급 · 3일 이내", []), ("week", "이번 주 (7일 이내)", []),
               ("later", "이후", [])]
    idx = {k: b for k, _, b in buckets}
    for i in items:
        d = i.days_left
        if d is not None and d < 0:
            idx["overdue"].append(i)
        elif i.priority_level == "urgent":
            idx["urgent"].append(i)
        elif d is not None and d <= 7:
            idx["week"].append(i)
        else:
            idx["later"].append(i)
    return {"buckets": buckets, "total": len(items), "item_changes": item_changes,
            "changes_map": {c["key"]: c for c in changes if c["key"] in used}}


@bp.route("/dashboard/employee/<int:emp_id>")
@admin_required
def dashboard_employee(emp_id):
    """선택한 직원의 생애주기 패널 (조각 HTML)"""
    refresh_overdue()
    emp = db.get_or_404(Employee, emp_id)
    return render_template("admin/_journey.html", j=journey_context(emp, request.args.get("stage", type=int)))


@bp.route("/overview")
@admin_required
def overview():
    refresh_overdue()
    from ..esrm.service import sync_status

    today = date.today()
    stages = LifecycleStage.query.filter_by(is_active=True).order_by(LifecycleStage.order_no).all()
    counts = dict(db.session.query(Employee.current_stage_id, func.count(Employee.id))
                  .filter(Employee.is_active.is_(True)).group_by(Employee.current_stage_id).all())
    active = Employee.query.filter_by(is_active=True)
    visa_alerts = (active.filter(Employee.visa_expiry <= today + timedelta(days=90))
                   .order_by(Employee.visa_expiry).all())
    overdue = (ChecklistItem.query.join(Employee).filter(Employee.is_active.is_(True), ChecklistItem.status == "overdue")
               .order_by(ChecklistItem.due_date).all())
    week_end = today + timedelta(days=6 - today.weekday())
    month_end = (today.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)

    def due_items(end):
        return (ChecklistItem.query.join(Employee).filter(
            Employee.is_active.is_(True), ChecklistItem.status != "done",
            ChecklistItem.due_date >= today, ChecklistItem.due_date <= end).order_by(ChecklistItem.due_date).all())

    recent_logs = ActivityLog.query.order_by(ActivityLog.created_at.desc()).limit(10).all()
    recent_laws = (Law.query.filter(Law.amended_on >= today - timedelta(days=90))
                   .order_by(Law.amended_on.desc()).all())
    review_count = (ChecklistTemplate.query.filter_by(needs_review=True).count()
                    + Playbook.query.filter_by(needs_review=True).count())
    inquiries = Inquiry.query.filter_by(status="open").order_by(Inquiry.created_at.desc()).all()
    new_docs = Document.query.filter_by(reviewed=False).order_by(Document.uploaded_at.desc()).limit(10).all()
    open_situations = Situation.query.filter(Situation.status != "closed").order_by(Situation.created_at.desc()).all()
    from ..models import ESRMSyncLog

    esrm_failed = (ESRMSyncLog.query.filter_by(status="failed", resolved=False)
                   .order_by(ESRMSyncLog.synced_at.desc()).limit(5).all())
    return render_template(
        "admin/overview.html", stages=stages, counts=counts, total=active.count(), visa_alerts=visa_alerts,
        overdue=overdue, week_items=due_items(week_end), month_items=due_items(month_end), recent_logs=recent_logs,
        recent_laws=recent_laws, review_count=review_count, inquiries=inquiries, esrm=sync_status(),
        esrm_failed=esrm_failed, new_docs=new_docs, open_situations=open_situations,
    )


@bp.route("/api/stage-counts")
@admin_required
def api_stage_counts():
    stages = LifecycleStage.query.filter_by(is_active=True).order_by(LifecycleStage.order_no).all()
    counts = dict(db.session.query(Employee.current_stage_id, func.count(Employee.id))
                  .filter(Employee.is_active.is_(True)).group_by(Employee.current_stage_id).all())
    lang = session.get("lang", "ko")
    return jsonify({"labels": [s.label(lang) for s in stages], "data": [counts.get(s.id, 0) for s in stages],
                    "colors": [s.color for s in stages]})


# ================================================================ 조직원 목록
def _filtered_employees():
    q = Employee.query
    a = request.args
    if a.get("inactive") != "1":
        q = q.filter(Employee.is_active.is_(True))
    if a.get("q"):
        like = f"%{a['q']}%"
        q = q.filter(or_(Employee.name_ko.ilike(like), Employee.name_en.ilike(like), Employee.emp_no.ilike(like)))
    if a.get("country"):
        q = q.filter(Employee.country == a["country"])
    if a.get("client") == "none":
        q = q.filter(Employee.client_id.is_(None))
    elif a.get("client", "").isdigit():
        q = q.filter(Employee.client_id == int(a["client"]))
    for field in ("nationality", "visa_type", "department"):
        if a.get(field):
            q = q.filter(getattr(Employee, field) == a[field])
    if a.get("stage"):
        q = q.filter(Employee.current_stage_id == int(a["stage"]))
    if a.get("manager"):
        q = q.filter(Employee.manager_id == int(a["manager"]))
    sort = a.get("sort", "client")
    direction = a.get("dir", "asc")
    col = {"emp_no": Employee.emp_no, "name": Employee.name_ko, "hire": Employee.hire_date,
           "visa": Employee.visa_expiry, "nationality": Employee.nationality, "dept": Employee.department,
           "stage": Employee.current_stage_id}.get(sort)
    if sort == "client" or col is None:
        from ..direction import current_direction

        q = q.outerjoin(Client, Employee.client_id == Client.id)
        name = Client.name.desc() if direction == "desc" else Client.name.asc()
        if current_direction() == "outbound":
            return q.order_by(Employee.country.is_(None), Employee.country, Client.id.is_(None), name, Employee.name_ko)
        return q.order_by(Client.id.is_(None), name, Employee.name_ko)
    return q.order_by(col.desc() if direction == "desc" else col.asc())


@bp.route("/employees")
@admin_required
def employees():
    page = request.args.get("page", 1, type=int)
    pagination = _filtered_employees().paginate(page=page, per_page=20, error_out=False)
    opts = {
        "nationalities": [r[0] for r in db.session.query(Employee.nationality).distinct().order_by(Employee.nationality)],
        "departments": [r[0] for r in db.session.query(Employee.department).distinct().order_by(Employee.department) if r[0]],
        "visas": sorted({r[0] for r in db.session.query(Employee.visa_type).distinct()} | set(VISA_TYPES)),
        "stages": LifecycleStage.query.order_by(LifecycleStage.order_no).all(),
        "managers": managers(),
        "clients": Client.query.order_by(Client.name).all(),
        "countries": [r[0] for r in db.session.query(Employee.country).distinct().order_by(Employee.country) if r[0]],
    }
    progress = {e.id: stage_progress(e)[0] for e in pagination.items}
    return render_template("admin/employees.html", pagination=pagination, opts=opts, progress=progress)


def _read_form(form, emp=None):
    data, errors = {}, []
    for f in EMP_FIELDS:
        val = (form.get(f) or "").strip()
        if f in DATE_FIELDS:
            try:
                val = parse_date(val)
            except ValueError as e:
                errors.append(str(e))
                val = None
        data[f] = val or None
    for f, label in REQUIRED.items():
        if not data.get(f):
            errors.append(f"{label}은(는) 필수입니다.")
    if data.get("emp_no"):
        dup = Employee.query.filter_by(emp_no=data["emp_no"]).first()
        if dup and (not emp or dup.id != emp.id):
            errors.append("이미 사용 중인 사번입니다.")
    mgr = form.get("manager_id", type=int)
    data["manager_id"] = mgr or (current_user.id if current_user.is_admin else None)
    stage_id = form.get("current_stage_id", type=int)
    if stage_id:
        data["current_stage_id"] = stage_id
    data["client_id"] = form.get("client_id", type=int) or None
    from ..direction import current_direction

    if not emp:
        data["direction"] = current_direction() or "inbound"
    if (emp.direction if emp else data.get("direction")) == "outbound" and not data.get("country"):
        errors.append("파견 국가는 필수입니다.")
    if data.get("chat_type") not in CHAT_TYPES:
        data["chat_type"] = None
    return data, errors


@bp.route("/employees/new", methods=["GET", "POST"])
@admin_required
def employee_new():
    if request.method == "POST":
        data, errors = _read_form(request.form)
        if not errors:
            data["emp_no"] = data["emp_no"] or next_emp_no()
            if User.query.filter_by(login_id=data["emp_no"].lower()).first():
                errors.append("같은 로그인 ID가 이미 있습니다.")
        if errors:
            for e in errors:
                flash(e, "danger")
            return render_template("admin/employee_form.html", emp=None, form=request.form, stages=_stages(),
                                   managers=managers(), visas=VISA_TYPES, clients=_clients())
        emp = create_employee(data)
        db.session.commit()
        flash(f"{emp.name_ko} 직원을 등록했습니다. 로그인 ID: {emp.emp_no.lower()} / 초기 비밀번호: 1234", "success")
        return redirect(url_for("admin.employee_detail", emp_id=emp.id))
    return render_template("admin/employee_form.html", emp=None, form={"emp_no": next_emp_no(), "client_id": request.args.get("client_id", ""),
                                                    "nationality": "대한민국" if session.get("direction") == "outbound" else "",
                                                    "language": "ko" if session.get("direction") == "outbound" else "en"}, stages=_stages(),
                           managers=managers(), visas=VISA_TYPES, clients=_clients())


def _clients():
    return Client.query.filter_by(is_active=True).order_by(Client.name).all()


def _stages():
    return LifecycleStage.query.filter_by(is_active=True).order_by(LifecycleStage.order_no).all()


@bp.route("/employees/<int:emp_id>/edit", methods=["GET", "POST"])
@admin_required
def employee_edit(emp_id):
    emp = db.get_or_404(Employee, emp_id)
    if request.method == "POST":
        data, errors = _read_form(request.form, emp)
        if errors:
            for e in errors:
                flash(e, "danger")
            return render_template("admin/employee_form.html", emp=emp, form=request.form, stages=_stages(),
                                   managers=managers(), visas=VISA_TYPES, clients=_clients())
        new_stage = data.pop("current_stage_id", None)
        data["emp_no"] = data["emp_no"] or emp.emp_no
        for k, v in data.items():
            setattr(emp, k, v)
        if new_stage and new_stage != emp.current_stage_id:
            from ..services import change_stage

            change_stage(emp, db.session.get(LifecycleStage, new_stage))
        db.session.commit()
        flash("직원 정보를 수정했습니다.", "success")
        return redirect(url_for("admin.employee_detail", emp_id=emp.id))
    form = {f: getattr(emp, f) for f in EMP_FIELDS}
    form.update(manager_id=emp.manager_id, current_stage_id=emp.current_stage_id, client_id=emp.client_id)
    return render_template("admin/employee_form.html", emp=emp, form=form, stages=_stages(), managers=managers(),
                           visas=VISA_TYPES, clients=_clients())


@bp.route("/employees/<int:emp_id>/deactivate", methods=["POST"])
@admin_required
def employee_deactivate(emp_id):
    emp = db.get_or_404(Employee, emp_id)
    emp.is_active = False
    if emp.user:
        emp.user.is_active_flag = False
    db.session.commit()
    flash(f"{emp.name_ko} 직원을 비활성 처리했습니다. 이력은 보존되며 '비활성 포함'으로 조회할 수 있습니다.", "warning")
    return redirect(url_for("admin.employees"))


@bp.route("/employees/<int:emp_id>/restore", methods=["POST"])
@admin_required
def employee_restore(emp_id):
    emp = db.get_or_404(Employee, emp_id)
    emp.is_active = True
    if emp.user:
        emp.user.is_active_flag = True
    db.session.commit()
    flash(f"{emp.name_ko} 직원을 다시 활성화했습니다.", "success")
    return redirect(url_for("admin.employee_detail", emp_id=emp.id))


@bp.route("/employees/<int:emp_id>")
@admin_required
def employee_detail(emp_id):
    emp = db.get_or_404(Employee, emp_id)
    pct, done, total = stage_progress(emp)
    logs = (ActivityLog.query.filter_by(employee_id=emp.id).order_by(ActivityLog.created_at.desc()).limit(200).all())
    stages = LifecycleStage.query.filter_by(is_active=True).order_by(LifecycleStage.order_no).all()
    docs = Document.query.filter_by(employee_id=emp.id).order_by(Document.uploaded_at.desc()).all()
    open_items = [i for i in emp.checklist_items if i.status != "done"]
    open_tasks = [t for t in emp.tasks if t.progress < 100]
    situations = Situation.query.filter_by(employee_id=emp.id).order_by(Situation.created_at.desc()).all()
    inquiries = Inquiry.query.filter_by(employee_id=emp.id).order_by(Inquiry.created_at.desc()).all()
    from ..services import search_cases

    similar = search_cases(visa=emp.visa_type, nationality=emp.nationality, strict_filter=False, limit=5)
    return render_template(
        "admin/employee_detail.html", emp=emp, pct=pct, done=done, total=total, logs=logs, stages=stages,
        docs=docs, open_items=open_items, open_tasks=open_tasks, situations=situations, inquiries=inquiries,
        stage_complete=is_stage_complete(emp), next_st=next_stage(emp.stage), similar=similar, managers=managers(),
    )


@bp.route("/employees/<int:emp_id>/manager", methods=["POST"])
@admin_required
def employee_change_manager(emp_id):
    emp = db.get_or_404(Employee, emp_id)
    new_mgr = request.form.get("manager_id", type=int)
    if new_mgr and new_mgr != emp.manager_id:
        emp.manager_id = new_mgr
        # 미완료 항목 담당자도 함께 인계
        for i in emp.checklist_items:
            if i.status != "done":
                i.assignee_id = new_mgr
        for t in emp.tasks:
            if t.progress < 100:
                t.assignee_id = new_mgr
        db.session.commit()
        flash("담당 관리자를 변경하고 진행 중 항목을 인계했습니다.", "success")
    return redirect(url_for("admin.employee_detail", emp_id=emp.id))


# ================================================================ CSV
def _csv_response(rows, filename):
    buf = io.StringIO()
    writer = csv.writer(buf)
    for r in rows:
        writer.writerow(r)
    data = "﻿" + buf.getvalue()  # 엑셀 한글 깨짐 방지 (UTF-8 BOM)
    return Response(data, mimetype="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f"attachment; filename={filename}"})


@bp.route("/employees/export")
@admin_required
def employees_export():
    rows = [CSV_HEADERS]
    for e in _filtered_employees().all():
        rows.append([e.emp_no, e.name_ko, e.name_en, e.nationality, e.department, e.position, e.hire_date,
                     e.entry_date or "", e.visa_type, e.visa_expiry, e.contract_end or "", e.resignation_date or "",
                     e.address or "", e.phone or "", e.email or "", e.language or "",
                     e.stage.code if e.stage else "", e.manager_id or "", e.client.name if e.client else "", e.country or ""])
    return _csv_response(rows, f"employees_{date.today():%Y%m%d}.csv")


@bp.route("/employees/import/template")
@admin_required
def employees_import_template():
    return _csv_response([CSV_HEADERS, ["", "홍길동", "Hong Gil-dong", "베트남", "생산1팀", "사원", "2026-12-01", "2026-11-28",
                                        "E-9", "2029-11-27", "2029-11-27", "", "경기도 안산시", "010-0000-0000",
                                        "hong@example.com", "vi", "RECRUIT", "", "", ""]], "employee_import_template.csv")


def _decode(raw: bytes) -> str:
    for enc in ("utf-8-sig", "cp949", "euc-kr"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    raise ValueError("파일 인코딩을 인식할 수 없습니다 (UTF-8 또는 CP949 로 저장해 주세요).")


def _import_path(token):
    from pathlib import Path

    from flask import current_app

    folder = Path(current_app.instance_path) / "imports"
    folder.mkdir(exist_ok=True)
    return folder / f"{token}.csv"


def _save_import(text):
    import uuid

    token = uuid.uuid4().hex
    _import_path(token).write_text(text, encoding="utf-8")
    return token


def _load_import(token):
    if not token or not token.isalnum():
        return None
    p = _import_path(token)
    if not p.exists():
        return None
    text = p.read_text(encoding="utf-8")
    p.unlink()
    return text


def _parse_import(text):
    reader = csv.reader(io.StringIO(text))
    header = next(reader, None)
    if not header or [h.strip() for h in header[:len(CSV_HEADERS)]] != CSV_HEADERS[:len(header)]:
        if not header or header[0].strip() != CSV_HEADERS[0]:
            raise ValueError("양식의 머리글이 다릅니다. 양식 파일을 내려받아 사용해 주세요.")
    stages = {s.code: s.id for s in LifecycleStage.query.all()}
    keys = ["emp_no", "name_ko", "name_en", "nationality", "department", "position", "hire_date", "entry_date",
            "visa_type", "visa_expiry", "contract_end", "resignation_date", "address", "phone", "email", "language",
            "stage", "manager_id", "client", "country"]
    clients = {c.name: c.id for c in Client.query.all()}
    rows, seen = [], set()
    for n, raw in enumerate(reader, start=2):
        if not any(c.strip() for c in raw):
            continue
        raw = (raw + [""] * len(keys))[:len(keys)]
        rec = {k: v.strip() for k, v in zip(keys, raw)}
        errs = []
        for f in DATE_FIELDS:
            try:
                rec[f] = parse_date(rec[f])
            except ValueError as e:
                errs.append(str(e))
                rec[f] = None
        for f, label in REQUIRED.items():
            if not rec.get(f):
                errs.append(f"{label} 누락")
        if rec["emp_no"]:
            if rec["emp_no"] in seen or Employee.query.filter_by(emp_no=rec["emp_no"]).first():
                errs.append("사번 중복")
            seen.add(rec["emp_no"])
        if rec["stage"] and rec["stage"] not in stages:
            errs.append("단계코드 오류")
        rec["current_stage_id"] = stages.get(rec.pop("stage")) if rec.get("stage") else None
        try:
            rec["manager_id"] = int(rec["manager_id"]) if rec["manager_id"] else current_user.id
        except ValueError:
            errs.append("담당자ID 오류")
            rec["manager_id"] = current_user.id
        rec["country"] = rec.get("country") or None
        from ..direction import current_direction

        rec["direction"] = current_direction() or "inbound"
        cname = rec.pop("client", "")
        rec["client_id"] = clients.get(cname) if cname else None
        if cname and not rec["client_id"]:
            errs.append(f"고객사 '{cname}' 없음")
        rows.append({"line": n, "data": rec, "errors": errs})
    return rows


@bp.route("/employees/import", methods=["GET", "POST"])
@admin_required
def employees_import():
    if request.method == "POST":
        if request.form.get("confirm") == "1":
            text = _load_import(session.pop("import_token", None))
            if not text:
                flash("미리보기 정보가 만료되었습니다. 다시 업로드해 주세요.", "warning")
                return redirect(url_for("admin.employees_import"))
            rows = _parse_import(text)
            ok = 0
            for r in rows:
                if r["errors"]:
                    continue
                data = {k: (v or None) for k, v in r["data"].items()}
                data["emp_no"] = data["emp_no"] or next_emp_no()
                create_employee(data)
                db.session.flush()
                ok += 1
            log_activity("import", f"CSV 일괄 등록 {ok}건")
            db.session.commit()
            flash(f"{ok}명을 등록했습니다. 오류 행 {sum(1 for r in rows if r['errors'])}건은 건너뛰었습니다.", "success")
            return redirect(url_for("admin.employees"))
        f = request.files.get("file")
        if not f or not f.filename:
            flash("CSV 파일을 선택해 주세요.", "warning")
            return redirect(url_for("admin.employees_import"))
        try:
            text = _decode(f.read())
            rows = _parse_import(text)
        except ValueError as e:
            flash(str(e), "danger")
            return redirect(url_for("admin.employees_import"))
        session["import_token"] = _save_import(text)
        return render_template("admin/employee_import.html", rows=rows)
    return render_template("admin/employee_import.html", rows=None)


# ================================================================ 이력
def _filtered_logs():
    q = ActivityLog.query
    a = request.args
    try:
        if a.get("start"):
            q = q.filter(ActivityLog.created_at >= datetime.combine(parse_date(a["start"]), datetime.min.time()))
        if a.get("end"):
            q = q.filter(ActivityLog.created_at < datetime.combine(parse_date(a["end"]) + timedelta(days=1),
                                                                   datetime.min.time()))
    except ValueError:
        flash("날짜 형식이 올바르지 않습니다.", "warning")
    if a.get("employee"):
        q = q.filter(ActivityLog.employee_id == int(a["employee"]))
    if a.get("actor"):
        q = q.filter(ActivityLog.actor_name == a["actor"])
    if a.get("action"):
        q = q.filter(ActivityLog.action == a["action"])
    if a.get("entity"):
        q = q.filter(ActivityLog.entity_type == a["entity"])
    if a.get("source"):
        q = q.filter(ActivityLog.source == a["source"])
    if a.get("q"):
        q = q.filter(ActivityLog.description.ilike(f"%{a['q']}%"))
    return q.order_by(ActivityLog.created_at.desc())


@bp.route("/logs")
@admin_required
def logs():
    page = request.args.get("page", 1, type=int)
    pagination = _filtered_logs().paginate(page=page, per_page=50, error_out=False)
    opts = {
        "employees": Employee.query.order_by(Employee.name_ko).all(),
        "actors": [r[0] for r in db.session.query(ActivityLog.actor_name).distinct() if r[0]],
        "actions": [r[0] for r in db.session.query(ActivityLog.action).distinct() if r[0]],
        "entities": [r[0] for r in db.session.query(ActivityLog.entity_type).distinct() if r[0]],
    }
    return render_template("admin/logs.html", pagination=pagination, opts=opts)


@bp.route("/logs/export")
@admin_required
def logs_export():
    rows = [["일시", "작업자", "출처", "직원", "대상", "작업", "필드", "이전 값", "변경 값", "설명"]]
    for l in _filtered_logs().limit(10000).all():
        rows.append([l.created_at.strftime("%Y-%m-%d %H:%M:%S"), l.actor_name, l.source,
                     l.employee.name_ko if l.employee else "", l.entity_type, l.action, l.field_name or "",
                     l.old_value or "", l.new_value or "", l.description or ""])
    return _csv_response(rows, f"activity_logs_{date.today():%Y%m%d}.csv")


# ================================================================ 문의
@bp.route("/inquiries")
@admin_required
def inquiries():
    emp_id = request.args.get("emp", type=int)
    emp = db.session.get(Employee, emp_id) if emp_id else None
    status = request.args.get("status", "all" if emp else "open")
    q = Inquiry.query
    if status in ("open", "answered"):
        q = q.filter_by(status=status)
    if emp:
        q = q.filter_by(employee_id=emp.id)
    return render_template("admin/inquiries.html", items=q.order_by(Inquiry.created_at.desc()).all(), status=status,
                           emp=emp)


@bp.route("/inquiries/<int:inq_id>/answer", methods=["POST"])
@admin_required
def inquiry_answer(inq_id):
    inq = db.get_or_404(Inquiry, inq_id)
    answer = request.form.get("answer", "").strip()
    if not answer:
        flash("답변 내용을 입력해 주세요.", "warning")
    else:
        inq.answer = answer
        inq.status = "answered"
        inq.answered_at = datetime.now()
        log_activity("inquiry_answer", f"문의 답변: {inq.subject}", employee_id=inq.employee_id)
        db.session.commit()
        flash("답변을 등록했습니다.", "success")
    return redirect(request.referrer or url_for("admin.inquiries"))


@bp.route("/documents/<int:doc_id>/reviewed", methods=["POST"])
@admin_required
def document_reviewed(doc_id):
    doc = db.get_or_404(Document, doc_id)
    doc.reviewed = True
    db.session.commit()
    return redirect(request.referrer or url_for("admin.dashboard"))


# ================================================================ 알림
@bp.route("/notifications")
@admin_required
def notifications():
    from ..models import Notification, NotificationRead

    kind = request.args.get("kind")
    q = Notification.query
    if kind == "case":
        q = q.filter(Notification.kind.like("case%"))
    elif kind == "law":
        q = q.filter(Notification.kind.like("law%"))
    rows = q.order_by(Notification.created_at.desc()).limit(200).all()
    read = {r[0] for r in db.session.query(NotificationRead.notification_id).filter_by(user_id=current_user.id)}
    return render_template("admin/notifications.html", rows=rows, read=read, kind=kind)


def _mark_read(ids):
    from ..models import NotificationRead

    have = {r[0] for r in db.session.query(NotificationRead.notification_id)
            .filter(NotificationRead.user_id == current_user.id, NotificationRead.notification_id.in_(ids))}
    for i in set(ids) - have:
        db.session.add(NotificationRead(notification_id=i, user_id=current_user.id))
    db.session.info["skip_activity_log"] = True
    try:
        db.session.commit()
    finally:
        db.session.info["skip_activity_log"] = False


@bp.route("/notifications/<int:nid>/go")
@admin_required
def notification_go(nid):
    from ..models import Notification

    n = db.get_or_404(Notification, nid)
    _mark_read([n.id])
    return redirect(n.link or url_for("admin.notifications"))


@bp.route("/notifications/read", methods=["POST"])
@admin_required
def notifications_read():
    from ..models import Notification

    data = request.get_json(silent=True) or {}
    ids = [int(i) for i in data.get("ids", []) if str(i).isdigit()]
    if request.form.get("all") == "1" or data.get("all"):
        ids = [n.id for n in Notification.query.all()]
    _mark_read(ids)
    if request.is_json:
        return jsonify({"ok": True, "count": len(ids)})
    flash("알림을 모두 읽음으로 표시했습니다.", "success")
    return redirect(request.referrer or url_for("admin.notifications"))


# ================================================================ 오른쪽 아래 떠 있는 패널: 변경·필요 서류 / 메모
@bp.route("/panel/docs")
@admin_required
def panel_docs():
    """변경된 서류·절차(최근 6개월 법령 개정 → 영향 업무·서류, 새/수정 사례) + 곧 필요한 서류"""
    from ..services import recent_changes

    emp_id = request.args.get("emp", type=int)
    emp = db.session.get(Employee, emp_id) if emp_id else None
    law_changes, case_changes = [], []
    for ch in recent_changes(current_user.id):
        if ch["type"] == "law":
            tpls = ChecklistTemplate.query.filter_by(law_id=ch["id"], is_active=True).all()
            open_items = ChecklistItem.query.join(Employee).filter(
                ChecklistItem.law_id == ch["id"], ChecklistItem.status != "done", Employee.is_active.is_(True)).all()
            if emp:
                open_items = [i for i in open_items if i.employee_id == emp.id]
            docs = []
            for t in tpls:
                for d in t.required_docs or []:
                    if d not in docs:
                        docs.append(d)
            pbs = Playbook.query.filter(Playbook.laws.any(Law.id == ch["id"])).all()
            law_changes.append({**ch, "templates": tpls, "docs": docs, "open_items": open_items, "playbooks": pbs,
                                "needs_review": any(t.needs_review for t in tpls) or any(p.needs_review for p in pbs)})
        else:
            case_changes.append(ch)
    # 곧 필요한 서류 (기한 지남 + 21일 이내)
    if emp:
        emps = [emp]
    else:
        emps = Employee.query.filter_by(is_active=True, manager_id=current_user.id).all() or \
            Employee.query.filter_by(is_active=True).all()
    limit = date.today() + timedelta(days=21)
    needed = [i for e in emps for i in _open_items(e) if i.required_docs and (i.due_date is None or i.due_date <= limit)]
    needed.sort(key=lambda i: (i.due_date or date.max))
    return render_template("admin/_docs_panel.html", emp=emp, law_changes=law_changes, case_changes=case_changes,
                           needed=needed[:40])


def _own_memo(mid):
    from ..models import Memo

    m = db.get_or_404(Memo, mid)
    if m.user_id != current_user.id:
        abort(403)
    return m


@bp.route("/api/memos", methods=["GET", "POST"])
@admin_required
def api_memos():
    from ..models import Memo

    if request.method == "POST":
        data = request.get_json(silent=True) or {}
        content = (data.get("content") or "").strip()
        if not content:
            return jsonify({"ok": False, "error": "내용을 입력하세요."}), 400
        emp_id = data.get("employee_id") or None
        if emp_id and not db.session.get(Employee, int(emp_id)):
            emp_id = None
        m = Memo(user_id=current_user.id, content=content[:5000], employee_id=emp_id)
        db.session.add(m)
        db.session.commit()
        return jsonify({"ok": True, "memo": m.to_dict()})
    q = Memo.query.filter_by(user_id=current_user.id)
    emp_id = request.args.get("emp", type=int)
    flt = request.args.get("filter")
    if flt == "emp" and emp_id:
        q = q.filter_by(employee_id=emp_id)
    elif flt == "pinned":
        q = q.filter_by(pinned=True)
    rows = q.order_by(Memo.done.asc(), Memo.pinned.desc(), Memo.updated_at.desc()).limit(200).all()
    return jsonify([m.to_dict() for m in rows])


@bp.route("/api/memos/<int:mid>", methods=["PATCH", "DELETE"])
@admin_required
def api_memo(mid):
    m = _own_memo(mid)
    if request.method == "DELETE":
        db.session.delete(m)
        db.session.commit()
        return jsonify({"ok": True})
    data = request.get_json(silent=True) or {}
    if "content" in data:
        content = (data.get("content") or "").strip()
        if not content:
            return jsonify({"ok": False, "error": "내용을 입력하세요."}), 400
        m.content = content[:5000]
    for k in ("pinned", "done"):
        if k in data:
            setattr(m, k, bool(data[k]))
    db.session.commit()
    return jsonify({"ok": True, "memo": m.to_dict()})
