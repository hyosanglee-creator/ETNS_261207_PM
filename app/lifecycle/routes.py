"""생애주기: 단계 정의, 보드, 체크리스트 템플릿, 직원 체크리스트, 단계 전환, 서류 내려받기."""
from pathlib import Path

from flask import (
    Blueprint, abort, current_app, flash, jsonify, redirect, render_template, request, send_from_directory, url_for,
)
from flask_login import current_user, login_required

from ..extensions import db
from ..listeners import log_activity
from ..models import (
    VISA_LEAD_DAYS,
    BASE_DATE_TYPES, VISA_TYPES, ChecklistItem, ChecklistTemplate, Document, Employee, Law, LifecycleStage,
)
from ..services import (
    change_stage, is_stage_complete, next_stage, refresh_overdue, set_item_status, stage_progress,
)
from ..utils import admin_required, check_employee_access, parse_date

bp = Blueprint("lifecycle", __name__, url_prefix="/lifecycle")


# ================================================================ 단계 정의
@bp.route("/stages", methods=["GET", "POST"])
@admin_required
def stages():
    if request.method == "POST":
        sid = request.form.get("id", type=int)
        stage = db.session.get(LifecycleStage, sid) if sid else LifecycleStage()
        code = request.form.get("code", "").strip().upper()
        if not code or not request.form.get("name_ko"):
            flash("코드와 단계명은 필수입니다.", "danger")
            return redirect(url_for("lifecycle.stages"))
        dup = LifecycleStage.query.filter_by(code=code).execution_options(all_directions=True).first()
        if dup and dup.id != stage.id:
            flash("이미 있는 단계 코드입니다.", "danger")
            return redirect(url_for("lifecycle.stages"))
        stage.code = code
        stage.name_ko = request.form["name_ko"].strip()
        stage.name_en = request.form.get("name_en", "").strip()
        stage.order_no = request.form.get("order_no", type=int) or 99
        stage.description = request.form.get("description", "").strip()
        stage.color = request.form.get("color") or "#0d6efd"
        if not sid:
            from ..direction import current_direction

            stage.direction = current_direction() or "inbound"
            db.session.add(stage)
        log_activity("stage_definition", f"생애주기 단계 {'수정' if sid else '추가'}: {stage.name_ko}")
        db.session.commit()
        flash("단계를 저장했습니다.", "success")
        return redirect(url_for("lifecycle.stages"))
    rows = LifecycleStage.query.order_by(LifecycleStage.order_no).all()
    usage = {s.id: Employee.query.filter_by(current_stage_id=s.id, is_active=True).count() for s in rows}
    return render_template("lifecycle/stages.html", stages=rows, usage=usage)


@bp.route("/stages/<int:sid>/toggle", methods=["POST"])
@admin_required
def stage_toggle(sid):
    stage = db.get_or_404(LifecycleStage, sid)
    if stage.is_active and Employee.query.filter_by(current_stage_id=sid, is_active=True).count():
        flash("이 단계에 직원이 있어 비활성화할 수 없습니다.", "danger")
    else:
        stage.is_active = not stage.is_active
        db.session.commit()
        flash(f"'{stage.name_ko}' 단계를 {'활성화' if stage.is_active else '비활성화'}했습니다.", "success")
    return redirect(url_for("lifecycle.stages"))


# ================================================================ 보드
@bp.route("/")
@bp.route("/board")
@admin_required
def board():
    stages = LifecycleStage.query.filter_by(is_active=True).order_by(LifecycleStage.order_no).all()
    emps = Employee.query.filter_by(is_active=True).order_by(Employee.name_ko).all()
    cols = {s.id: [] for s in stages}
    for e in emps:
        cols.setdefault(e.current_stage_id, []).append(e)
    progress = {e.id: stage_progress(e) for e in emps}
    complete = {e.id: is_stage_complete(e) for e in emps}
    return render_template("lifecycle/board.html", stages=stages, cols=cols, progress=progress, complete=complete)


# ================================================================ 템플릿
@bp.route("/templates")
@admin_required
def templates():
    stages = LifecycleStage.query.order_by(LifecycleStage.order_no).all()
    review_only = request.args.get("review") == "1"
    return render_template("lifecycle/templates.html", stages=stages, review_only=review_only)


@bp.route("/templates/new", methods=["GET", "POST"])
@bp.route("/templates/<int:tid>/edit", methods=["GET", "POST"])
@admin_required
def template_form(tid=None):
    tpl = db.get_or_404(ChecklistTemplate, tid) if tid else None
    if request.method == "POST":
        f = request.form
        if not f.get("title") or not f.get("stage_id"):
            flash("단계와 항목명은 필수입니다.", "danger")
        else:
            t = tpl or ChecklistTemplate()
            t.stage_id = int(f["stage_id"])
            t.title = f["title"].strip()
            t.description = f.get("description", "").strip()
            t.base_date_type = f.get("base_date_type", "stage_start")
            t.offset_days = f.get("offset_days", type=int) or 0
            if t.base_date_type == "visa_expiry" and t.offset_days > -VISA_LEAD_DAYS:
                flash(f"비자 업무는 만료 최소 {VISA_LEAD_DAYS}일 전 기준이라 오프셋을 -{VISA_LEAD_DAYS}일로 맞췄습니다.", "warning")
                t.offset_days = -VISA_LEAD_DAYS
            t.duration_days = f.get("duration_days", type=int) or 7
            t.required_docs = [x.strip() for x in f.get("required_docs", "").split(",") if x.strip()]
            t.visa_filter = f.getlist("visa_filter")
            t.law_id = f.get("law_id", type=int) or None
            t.guide_url = f.get("guide_url", "").strip() or None
            t.order_no = f.get("order_no", type=int) or 1
            t.is_active = f.get("is_active") == "1"
            if not tpl:
                db.session.add(t)
            log_activity("template", f"체크리스트 템플릿 {'수정' if tpl else '추가'}: {t.title}")
            db.session.commit()
            flash("템플릿을 저장했습니다.", "success")
            return redirect(url_for("lifecycle.templates"))
    return render_template("lifecycle/template_form.html", tpl=tpl, stages=LifecycleStage.query.order_by(LifecycleStage.order_no).all(),
                           laws=Law.query.order_by(Law.name, Law.article).all(), base_types=BASE_DATE_TYPES, visas=VISA_TYPES)


@bp.route("/templates/<int:tid>/reviewed", methods=["POST"])
@admin_required
def template_reviewed(tid):
    t = db.get_or_404(ChecklistTemplate, tid)
    t.needs_review = False
    log_activity("review_done", f"템플릿 검토 완료: {t.title}")
    db.session.commit()
    flash("검토 완료로 표시했습니다.", "success")
    return redirect(request.referrer or url_for("lifecycle.templates"))


# ================================================================ 직원 체크리스트
@bp.route("/checklist/<int:emp_id>")
@login_required
def checklist(emp_id):
    check_employee_access(emp_id)
    if current_user.role != "admin":
        return redirect(url_for("employee.checklist"))
    refresh_overdue()
    emp = db.get_or_404(Employee, emp_id)
    stages = LifecycleStage.query.order_by(LifecycleStage.order_no).all()
    groups = {}
    for i in sorted(emp.checklist_items, key=lambda x: x.due_date or __import__("datetime").date.max):
        key = ("situation", i.situation_id) if i.situation_id else ("stage", i.stage_id)
        groups.setdefault(key, []).append(i)
    pct, done, total = stage_progress(emp)
    return render_template("lifecycle/checklist.html", emp=emp, stages=stages, groups=groups, pct=pct, done=done,
                           total=total, stage_complete=is_stage_complete(emp), next_st=next_stage(emp.stage),
                           stage_map={s.id: s for s in stages})


def _after_status_change(item):
    """완료 후 단계의 모든 항목이 끝났는지 알려준다."""
    emp = item.employee
    return is_stage_complete(emp), next_stage(emp.stage)


@bp.route("/checklist/item/<int:item_id>/status", methods=["POST"])
@admin_required
def item_status(item_id):
    item = db.get_or_404(ChecklistItem, item_id)
    status = request.form.get("status")
    try:
        set_item_status(item, status)
    except ValueError:
        abort(400)
    db.session.commit()
    complete, nxt = _after_status_change(item)
    if status == "done":
        flash(f"'{item.title}' 완료. 이 경험을 사례로 남기려면 '사례로 저장'을 누르세요.", "success")
    if complete and nxt and not item.situation_id:
        flash(f"현재 단계의 모든 항목이 완료되었습니다. 다음 단계({nxt.name_ko})로 전환할 수 있습니다.", "info")
        return redirect(url_for("lifecycle.checklist", emp_id=item.employee_id, ask_advance=1))
    return redirect(request.referrer or url_for("lifecycle.checklist", emp_id=item.employee_id))


@bp.route("/api/checklist/<int:item_id>/status", methods=["PATCH", "POST"])
@admin_required
def api_item_status(item_id):
    item = db.get_or_404(ChecklistItem, item_id)
    data = request.get_json(silent=True) or {}
    try:
        set_item_status(item, data.get("status"))
    except ValueError:
        return jsonify({"ok": False, "error": "잘못된 상태"}), 400
    db.session.commit()
    complete, nxt = _after_status_change(item)
    return jsonify({"ok": True, "status": item.status, "stage_complete": complete,
                    "next_stage": nxt.name_ko if nxt else None})


@bp.route("/checklist/item/<int:item_id>/edit", methods=["POST"])
@admin_required
def item_edit(item_id):
    item = db.get_or_404(ChecklistItem, item_id)
    f = request.form
    try:
        due = parse_date(f.get("due_date"))
    except ValueError as e:
        flash(str(e), "danger")
        return redirect(request.referrer)
    if due and due != item.due_date:
        item.due_date = due
        if item.task:
            from ..services import update_task

            dur = (item.task.end_date - item.task.start_date).days
            from datetime import timedelta

            update_task(item.task, start=due - timedelta(days=dur), end=due)
    item.memo = f.get("memo", "").strip() or None
    if "priority" in f:
        item.priority = f.get("priority") or None
    if f.get("assignee_id", type=int):
        item.assignee_id = f.get("assignee_id", type=int)
        if item.task:
            item.task.assignee_id = item.assignee_id
    db.session.commit()
    flash("항목을 수정했습니다.", "success")
    return redirect(request.referrer or url_for("lifecycle.checklist", emp_id=item.employee_id))


@bp.route("/checklist/item/<int:item_id>/upload", methods=["POST"])
@admin_required
def item_upload(item_id):
    from ..employee.routes import save_upload

    item = db.get_or_404(ChecklistItem, item_id)
    try:
        doc = save_upload(request.files.get("file"), item.employee, item, request.form.get("doc_name"))
        doc.reviewed = True
        log_activity("document_upload", f"관리자 첨부: {doc.doc_name} ({item.title})", employee_id=item.employee_id,
                     entity_type="checklist_item", entity_id=item.id)
        db.session.commit()
        flash("첨부 파일을 저장했습니다.", "success")
    except ValueError as e:
        flash(str(e), "danger")
    return redirect(request.referrer or url_for("lifecycle.checklist", emp_id=item.employee_id))


@bp.route("/employee/<int:emp_id>/advance", methods=["POST"])
@admin_required
def advance(emp_id):
    emp = db.get_or_404(Employee, emp_id)
    target_id = request.form.get("stage_id", type=int)
    target = db.session.get(LifecycleStage, target_id) if target_id else next_stage(emp.stage)
    if not target:
        flash("다음 단계가 없습니다.", "warning")
    elif target.id == emp.current_stage_id:
        flash("이미 해당 단계입니다.", "info")
    else:
        created = change_stage(emp, target)
        db.session.commit()
        flash(f"{emp.name_ko}: '{target.name_ko}' 단계로 전환하고 체크리스트 {len(created)}건을 생성했습니다.", "success")
    return redirect(request.referrer or url_for("lifecycle.checklist", emp_id=emp.id))


# ================================================================ 서류 내려받기 (권한 확인)
@bp.route("/documents/<int:doc_id>")
@login_required
def document(doc_id):
    doc = db.get_or_404(Document, doc_id)
    check_employee_access(doc.employee_id)
    from .. import storage

    return storage.send(doc.file_path, doc.original_name or doc.file_path.rsplit("/", 1)[-1])
