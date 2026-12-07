"""고객사: 고객사(대분류) → 소속 외국인 임직원, 고객사 요청사항·계약 중요 조항 관리."""
import re
import uuid
from datetime import date
from pathlib import Path

from flask import Blueprint, abort, current_app, flash, redirect, render_template, request, send_from_directory, url_for
from flask_login import current_user
from werkzeug.utils import secure_filename

from .. import storage
from ..extensions import db
from ..models import NOTE_IMPORTANCE, NOTE_KINDS, Client, ClientNote, Employee
from ..utils import admin_required, allowed_file, parse_date

bp = Blueprint("clients", __name__, url_prefix="/clients")

CLIENT_FIELDS = ["name", "business_no", "industry", "contact_name", "contact_phone", "contact_email", "address",
                 "contract_start", "contract_end", "memo"]
CLIENT_DATES = {"contract_start", "contract_end"}
CONTRACT_EXTENSIONS = {"pdf", "doc", "docx", "hwp", "hwpx", "jpg", "jpeg", "png"}


def client_summary(client, summaries=None):
    """고객사 카드용 숫자: 인원·긴급·기한 지남·비자 임박"""
    from ..admin.routes import _emp_summary
    from ..models import VISA_LEAD_DAYS

    emps = client.active_employees
    sm = summaries or {e.id: _emp_summary(e) for e in emps}
    return {
        "people": len(emps),
        "urgent": sum(sm[e.id]["urgent"] for e in emps if e.id in sm),
        "overdue": sum(sm[e.id]["overdue"] for e in emps if e.id in sm),
        "visa": sum(1 for e in emps if e.visa_dday is not None and e.visa_dday <= VISA_LEAD_DAYS),
    }


@bp.route("/")
@admin_required
def index():
    show_inactive = request.args.get("inactive") == "1"
    q = Client.query if show_inactive else Client.query.filter_by(is_active=True)
    clients = q.order_by(Client.name).all()
    clients.sort(key=lambda c: ({"critical": 0, "high": 1}.get(c.alert_level, 2), c.name))
    unassigned = Employee.query.filter_by(is_active=True, client_id=None).order_by(Employee.name_ko).all()
    stats = {c.id: client_summary(c) for c in clients}
    return render_template("clients/index.html", clients=clients, stats=stats, unassigned=unassigned,
                           show_inactive=show_inactive)


@bp.route("/<int:client_id>")
@admin_required
def detail(client_id):
    client = db.get_or_404(Client, client_id)
    from ..admin.routes import _emp_summary
    from ..services import stage_progress

    emps = client.active_employees
    summaries = {e.id: _emp_summary(e) for e in emps}
    progress = {e.id: stage_progress(e)[0] for e in emps}
    others = (Employee.query.filter(Employee.is_active.is_(True))
              .filter((Employee.client_id != client.id) | Employee.client_id.is_(None))
              .order_by(Employee.name_ko).all())
    kind = request.args.get("kind")
    notes = [n for n in client.notes if not kind or n.kind == kind]
    notes = list(notes)
    notes.sort(key=lambda n: (n.status == "done", {"critical": 0, "high": 1}.get(n.importance, 2),
                              n.due_date or date.max, -n.id))
    return render_template("clients/detail.html", client=client, emps=emps, summaries=summaries, progress=progress,
                           others=others, notes=notes, kind=kind, stat=client_summary(client, summaries))


def _read_client_form(form, client=None):
    data, errors = {}, []
    for f in CLIENT_FIELDS:
        val = (form.get(f) or "").strip()
        if f in CLIENT_DATES:
            try:
                val = parse_date(val)
            except ValueError as e:
                errors.append(str(e))
                val = None
        data[f] = val or None
    if not data["name"]:
        errors.append("고객사 이름은 필수입니다.")
    else:
        dup = Client.query.filter_by(name=data["name"]).first()
        if dup and (not client or dup.id != client.id):
            errors.append("같은 이름의 고객사가 이미 있습니다.")
    if data["contract_start"] and data["contract_end"] and data["contract_end"] < data["contract_start"]:
        errors.append("계약 만료일이 시작일보다 빠릅니다.")
    return data, errors


@bp.route("/new", methods=["GET", "POST"])
@admin_required
def new():
    if request.method == "POST":
        data, errors = _read_client_form(request.form)
        if errors:
            for e in errors:
                flash(e, "danger")
            return render_template("clients/form.html", client=None, form=request.form)
        client = Client(**data)
        db.session.add(client)
        db.session.commit()
        flash(f"고객사 '{client.name}'을(를) 등록했습니다. 소속 직원을 연결하고 계약 조항을 등록해 주세요.", "success")
        return redirect(url_for("clients.detail", client_id=client.id))
    return render_template("clients/form.html", client=None, form={})


@bp.route("/<int:client_id>/edit", methods=["GET", "POST"])
@admin_required
def edit(client_id):
    client = db.get_or_404(Client, client_id)
    if request.method == "POST":
        data, errors = _read_client_form(request.form, client)
        if errors:
            for e in errors:
                flash(e, "danger")
            return render_template("clients/form.html", client=client, form=request.form)
        for k, v in data.items():
            setattr(client, k, v)
        db.session.commit()
        flash("고객사 정보를 수정했습니다.", "success")
        return redirect(url_for("clients.detail", client_id=client.id))
    return render_template("clients/form.html", client=client, form={f: getattr(client, f) for f in CLIENT_FIELDS})


@bp.route("/<int:client_id>/active", methods=["POST"])
@admin_required
def toggle_active(client_id):
    client = db.get_or_404(Client, client_id)
    client.is_active = not client.is_active
    db.session.commit()
    flash(f"'{client.name}' 고객사를 {'다시 활성화' if client.is_active else '비활성 처리'}했습니다.", "success")
    return redirect(url_for("clients.detail", client_id=client.id))


# ---------------------------------------------------------------- 소속 직원 연결
@bp.route("/<int:client_id>/employees", methods=["POST"])
@admin_required
def assign(client_id):
    client = db.get_or_404(Client, client_id)
    ids = [int(i) for i in request.form.getlist("employee_ids") if i.isdigit()]
    moved = 0
    for e in Employee.query.filter(Employee.id.in_(ids)).all():
        if e.client_id != client.id:
            e.client_id = client.id
            moved += 1
    db.session.commit()
    flash(f"{moved}명을 '{client.name}' 소속으로 연결했습니다." if moved else "선택한 직원이 없습니다.",
          "success" if moved else "warning")
    return redirect(request.form.get("next") or url_for("clients.detail", client_id=client.id))


@bp.route("/<int:client_id>/employees/<int:emp_id>/remove", methods=["POST"])
@admin_required
def unassign(client_id, emp_id):
    emp = db.get_or_404(Employee, emp_id)
    if emp.client_id != client_id:
        abort(404)
    emp.client_id = None
    db.session.commit()
    flash(f"{emp.name_ko} 직원을 고객사에서 뺐습니다. '미지정' 목록에서 다시 연결할 수 있습니다.", "warning")
    return redirect(url_for("clients.detail", client_id=client_id))


# ---------------------------------------------------------------- 요청사항·계약 조항
def _read_note_form(form):
    kind = form.get("kind") if form.get("kind") in NOTE_KINDS else "request"
    importance = form.get("importance") if form.get("importance") in NOTE_IMPORTANCE else "high"
    title = (form.get("title") or "").strip()
    try:
        due = parse_date((form.get("due_date") or "").strip())
    except ValueError:
        due = None
    raw_cost = re.sub(r"[^0-9]", "", form.get("cost") or "")
    return {"kind": kind, "importance": importance, "title": title[:200],
            "content": (form.get("content") or "").strip() or None,
            "source": (form.get("source") or "").strip()[:100] or None, "due_date": due,
            "cost": int(raw_cost) if raw_cost else None, "cost_paid": form.get("cost_paid") == "1"}


@bp.route("/<int:client_id>/notes", methods=["POST"])
@admin_required
def note_add(client_id):
    client = db.get_or_404(Client, client_id)
    data = _read_note_form(request.form)
    if not data["title"]:
        flash("제목을 입력해 주세요.", "warning")
    else:
        db.session.add(ClientNote(client=client, created_by=current_user.id, **data))
        db.session.commit()
        flash(f"{NOTE_KINDS[data['kind']]} 항목을 등록했습니다.", "success")
    return redirect(url_for("clients.detail", client_id=client.id, kind=request.args.get("kind")))


@bp.route("/notes/<int:note_id>/edit", methods=["POST"])
@admin_required
def note_edit(note_id):
    note = db.get_or_404(ClientNote, note_id)
    data = _read_note_form(request.form)
    if not data["title"]:
        flash("제목을 입력해 주세요.", "warning")
    else:
        for k, v in data.items():
            setattr(note, k, v)
        db.session.commit()
        flash("항목을 수정했습니다.", "success")
    return redirect(url_for("clients.detail", client_id=note.client_id))


@bp.route("/notes/<int:note_id>/toggle", methods=["POST"])
@admin_required
def note_toggle(note_id):
    note = db.get_or_404(ClientNote, note_id)
    note.status = "open" if note.status == "done" else "done"
    db.session.commit()
    return redirect(request.referrer or url_for("clients.detail", client_id=note.client_id))


@bp.route("/notes/<int:note_id>/delete", methods=["POST"])
@admin_required
def note_delete(note_id):
    note = db.get_or_404(ClientNote, note_id)
    cid = note.client_id
    db.session.delete(note)
    db.session.commit()
    flash("항목을 삭제했습니다.", "warning")
    return redirect(url_for("clients.detail", client_id=cid))


# ---------------------------------------------------------------- 계약서 파일
def _contract_path(client, name):
    return f"clients/{client.id}/{name}"


@bp.route("/<int:client_id>/contract", methods=["POST"])
@admin_required
def contract_upload(client_id):
    client = db.get_or_404(Client, client_id)
    f = request.files.get("file")
    if not f or not f.filename:
        flash("계약서 파일을 선택해 주세요.", "warning")
    elif not allowed_file(f.filename, CONTRACT_EXTENSIONS):
        flash("PDF, Word, 한글(HWP), 이미지 파일만 올릴 수 있습니다.", "danger")
    else:
        ext = f.filename.rsplit(".", 1)[1].lower()
        name = f"{secure_filename(f.filename.rsplit('.', 1)[0]) or 'contract'}_{uuid.uuid4().hex[:8]}.{ext}"
        try:
            storage.save(f, _contract_path(client, name))
        except ValueError as e:
            flash(str(e), "danger")
            return redirect(url_for("clients.detail", client_id=client.id))
        old = client.contract_file
        if old:
            storage.delete(_contract_path(client, old))
        client.contract_file = name
        client.contract_file_name = f.filename
        db.session.commit()
        flash("계약서를 올렸습니다. 계약서의 중요한 조항을 아래 '계약 조항'으로 등록하면 고객사 이름 옆에 표시됩니다.", "success")
    return redirect(url_for("clients.detail", client_id=client.id))


@bp.route("/<int:client_id>/contract")
@admin_required
def contract_download(client_id):
    client = db.get_or_404(Client, client_id)
    if not client.contract_file:
        abort(404)
    return storage.send(_contract_path(client, client.contract_file), client.contract_file_name or client.contract_file)
