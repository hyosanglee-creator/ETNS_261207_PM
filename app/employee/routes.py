"""직원 화면: 대시보드, 내 정보(연락처 수정), 내 체크리스트(서류 업로드), 내 일정, 문의."""
from datetime import date, timedelta
from pathlib import Path

from flask import Blueprint, current_app, flash, redirect, render_template, request, url_for
from flask_login import current_user
from werkzeug.utils import secure_filename

from ..extensions import db
from ..i18n import translate
from ..listeners import log_activity
from ..models import ChecklistItem, Document, Inquiry, LifecycleStage
from ..services import refresh_overdue, stage_progress
from ..utils import allowed_file, employee_required, get_lang

bp = Blueprint("employee", __name__, url_prefix="/employee")


def me():
    return current_user.employee


@bp.route("/dashboard")
@employee_required
def dashboard():
    refresh_overdue()
    emp = me()
    pct, done, total = stage_progress(emp)
    today = date.today()
    open_items = [i for i in emp.checklist_items if i.status != "done"]
    upcoming = [i for i in open_items if i.due_date and i.due_date <= today + timedelta(days=14)]
    submitted = {(d.checklist_item_id, d.doc_name) for d in Document.query.filter_by(employee_id=emp.id)}
    docs_needed = []
    for i in open_items:
        for doc in i.required_docs or []:
            if (i.id, doc) not in submitted:
                docs_needed.append((i, doc))
    stages = LifecycleStage.query.filter_by(is_active=True).order_by(LifecycleStage.order_no).all()
    answered = Inquiry.query.filter_by(employee_id=emp.id, status="answered").order_by(Inquiry.answered_at.desc()).limit(3).all()
    return render_template("employee/dashboard.html", emp=emp, pct=pct, done=done, total=total, upcoming=upcoming,
                           docs_needed=docs_needed, stages=stages, answered=answered)


@bp.route("/profile", methods=["GET", "POST"])
@employee_required
def profile():
    emp = me()
    lang = get_lang()
    if request.method == "POST":
        old_addr = emp.address
        emp.phone = request.form.get("phone", "").strip() or None
        emp.email = request.form.get("email", "").strip() or None
        emp.address = request.form.get("address", "").strip() or None
        db.session.commit()
        flash(translate("연락처가 수정되었습니다.", lang), "success")
        if old_addr != emp.address:
            flash(translate("체류지를 바꾸면 15일 이내에 체류지 변경 신고가 필요합니다. 담당 관리자에게 알려 주세요.", lang), "warning")
        return redirect(url_for("employee.profile"))
    return render_template("employee/profile.html", emp=emp)


@bp.route("/checklist")
@employee_required
def checklist():
    emp = me()
    stages = {s.id: s for s in LifecycleStage.query.all()}
    groups = {}
    for i in sorted(emp.checklist_items, key=lambda x: (stages[x.stage_id].order_no if x.stage_id else 99, x.due_date or date.max)):
        groups.setdefault(i.stage_id, []).append(i)
    return render_template("employee/checklist.html", emp=emp, groups=groups, stages=stages)


def save_upload(file, emp, item=None, doc_name=None):
    """업로드 파일 저장 (uploads/<employee_id>/). Document 객체 반환."""
    if not file or not file.filename:
        raise ValueError("파일을 선택해 주세요.")
    if not allowed_file(file.filename, current_app.config["ALLOWED_EXTENSIONS"]):
        raise ValueError("허용되지 않는 파일 형식입니다.")
    folder = Path(current_app.config["UPLOAD_FOLDER"]) / str(emp.id)
    folder.mkdir(parents=True, exist_ok=True)
    ext = file.filename.rsplit(".", 1)[1].lower()
    base = secure_filename(file.filename.rsplit(".", 1)[0]) or "file"
    from datetime import datetime

    stored = f"{datetime.now():%Y%m%d%H%M%S}_{base}.{ext}"
    file.save(folder / stored)
    doc = Document(employee_id=emp.id, checklist_item_id=item.id if item else None,
                   doc_name=doc_name or file.filename, file_path=f"{emp.id}/{stored}",
                   original_name=file.filename, uploaded_by=current_user.id)
    db.session.add(doc)
    return doc


@bp.route("/checklist/<int:item_id>/upload", methods=["POST"])
@employee_required
def upload(item_id):
    item = db.get_or_404(ChecklistItem, item_id)
    lang = get_lang()
    if item.employee_id != current_user.employee_id:
        from flask import abort

        abort(403)
    try:
        doc = save_upload(request.files.get("file"), item.employee, item, request.form.get("doc_name"))
    except ValueError as e:
        flash(translate(str(e), lang), "danger")
        return redirect(request.referrer or url_for("employee.checklist"))
    if item.status == "pending":
        item.status = "in_progress"
        if item.task and item.task.progress == 0:
            item.task.progress = 30
            item.task.status = "in_progress"
    log_activity("document_upload", f"서류 제출: {doc.doc_name} ({item.title})", employee_id=item.employee_id,
                 entity_type="checklist_item", entity_id=item.id)
    db.session.commit()
    flash(translate("파일이 업로드되었습니다.", lang), "success")
    return redirect(request.referrer or url_for("employee.checklist"))


@bp.route("/schedule")
@employee_required
def schedule():
    return redirect(url_for("gantt.employee_gantt", emp_id=current_user.employee_id))


@bp.route("/inquiries", methods=["GET", "POST"])
@employee_required
def inquiries():
    emp = me()
    lang = get_lang()
    if request.method == "POST":
        subject = request.form.get("subject", "").strip()
        content = request.form.get("content", "").strip()
        if subject and content:
            db.session.add(Inquiry(employee_id=emp.id, manager_id=emp.manager_id, subject=subject, content=content))
            log_activity("inquiry", f"문의 등록: {subject}", employee_id=emp.id)
            db.session.commit()
            flash(translate("문의가 접수되었습니다.", lang), "success")
        return redirect(url_for("employee.inquiries"))
    items = Inquiry.query.filter_by(employee_id=emp.id).order_by(Inquiry.created_at.desc()).all()
    return render_template("employee/inquiries.html", emp=emp, items=items)
