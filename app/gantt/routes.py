"""업무 간트차트: 전체·직원별 화면과 업무 API (드래그 수정 → DB·이력·ESRM 반영)."""
from datetime import date, timedelta

from flask import Blueprint, abort, flash, jsonify, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from ..extensions import db
from ..models import Employee, LifecycleStage, Task, User
from ..services import update_task
from ..utils import admin_required, check_employee_access, parse_date

bp = Blueprint("gantt", __name__, url_prefix="/gantt")


def _filter_opts():
    return {
        "employees": Employee.query.filter_by(is_active=True).order_by(Employee.name_ko).all(),
        "departments": sorted({e.department for e in Employee.query.filter_by(is_active=True) if e.department}),
        "stages": LifecycleStage.query.filter_by(is_active=True).order_by(LifecycleStage.order_no).all(),
        "assignees": User.query.filter_by(role="admin").all(),
    }


@bp.route("/")
@admin_required
def index():
    a = request.args
    defaults = {"start": a.get("start") or (date.today() - timedelta(days=30)).isoformat(),
                "end": a.get("end") or (date.today() + timedelta(days=90)).isoformat()}
    return render_template("gantt/gantt.html", emp=None, opts=_filter_opts(), args=a, defaults=defaults, readonly=False)


@bp.route("/employee/<int:emp_id>")
@login_required
def employee_gantt(emp_id):
    check_employee_access(emp_id)
    emp = db.get_or_404(Employee, emp_id)
    readonly = current_user.role != "admin"
    return render_template("gantt/gantt.html", emp=emp, opts=_filter_opts() if not readonly else None,
                           args=request.args, defaults={"start": "", "end": ""}, readonly=readonly)


def task_json(t: Task, with_emp_prefix=True):
    status = t.display_status
    deps = f"t{t.depends_on_id}" if t.depends_on_id else ""
    name = f"[{t.employee.name_ko}] {t.name}" if with_emp_prefix else t.name
    return {
        "id": f"t{t.id}", "task_id": t.id, "name": name, "start": t.start_date.isoformat(),
        "end": t.end_date.isoformat(), "progress": t.progress, "dependencies": deps,
        "custom_class": f"bar-{status}", "status": status, "employee": t.employee.name_ko,
        "employee_id": t.employee_id, "assignee": t.assignee.display_name if t.assignee else "",
        "stage": t.stage.name_ko if t.stage else "", "checklist_item_id": t.checklist_item_id,
        "checklist_status": t.checklist_item.status if t.checklist_item else None,
    }


@bp.route("/api/tasks")
@login_required
def api_tasks():
    a = request.args
    q = Task.query.join(Employee).filter(Employee.is_active.is_(True))
    emp_id = a.get("employee", type=int)
    if current_user.role != "admin":
        emp_id = current_user.employee_id  # 직원은 본인 업무만
    if emp_id:
        q = q.filter(Task.employee_id == emp_id)
    if a.get("department"):
        q = q.filter(Employee.department == a["department"])
    if a.get("stage", type=int):
        q = q.filter(Task.stage_id == a.get("stage", type=int))
    if a.get("assignee", type=int):
        q = q.filter(Task.assignee_id == a.get("assignee", type=int))
    try:
        if a.get("start"):
            q = q.filter(Task.end_date >= parse_date(a["start"]))
        if a.get("end"):
            q = q.filter(Task.start_date <= parse_date(a["end"]))
    except ValueError:
        return jsonify({"error": "날짜 형식 오류"}), 400
    tasks = q.order_by(Employee.name_ko, Task.start_date).all()
    ids = {t.id for t in tasks}
    out = []
    for t in tasks:
        j = task_json(t, with_emp_prefix=not emp_id)
        if t.depends_on_id not in ids:
            j["dependencies"] = ""
        out.append(j)
    return jsonify(out)


@bp.route("/api/tasks/<int:task_id>", methods=["PATCH"])
@admin_required
def api_update_task(task_id):
    t = db.get_or_404(Task, task_id)
    data = request.get_json(silent=True) or {}
    try:
        start = parse_date(data.get("start")) if data.get("start") else None
        end = parse_date(data.get("end")) if data.get("end") else None
        warning = None
        new_start = start or t.start_date
        if t.depends_on and new_start <= t.depends_on.end_date:
            warning = f"선행 업무 '{t.depends_on.name}'({t.depends_on.end_date}) 종료 전에 시작합니다."
        update_task(t, start=start, end=end, progress=data.get("progress"))
        db.session.commit()
    except ValueError as e:
        db.session.rollback()
        return jsonify({"ok": False, "error": str(e)}), 400
    return jsonify({"ok": True, "task": task_json(t), "warning": warning})


@bp.route("/tasks/new", methods=["POST"])
@admin_required
def task_new():
    f = request.form
    emp = db.get_or_404(Employee, f.get("employee_id", type=int))
    try:
        start, end = parse_date(f.get("start_date")), parse_date(f.get("end_date"))
        if not f.get("name") or not start or not end or end < start:
            raise ValueError("업무명과 올바른 시작·종료일을 입력해 주세요.")
    except ValueError as e:
        flash(str(e), "danger")
        return redirect(request.referrer or url_for("gantt.index"))
    db.session.add(Task(employee=emp, stage_id=emp.current_stage_id, name=f["name"].strip(), start_date=start,
                        end_date=end, progress=0, assignee_id=f.get("assignee_id", type=int) or emp.manager_id,
                        depends_on_id=f.get("depends_on_id", type=int) or None))
    db.session.commit()
    flash("업무를 추가했습니다.", "success")
    return redirect(request.referrer or url_for("gantt.index"))
