"""릴로케이션 3대 서비스 화면.

① 기한 대시보드 (/reloc/)           : 요약 카드 4개 + 사람별 한 줄 타임라인 + 오른쪽 패널
② 안내 묶음     (/reloc/package/…)  : 상황 선택 → 미리보기·수정 → 확인 후 발송 기록 → 돌아온 서류 대조
③ 기록 카드     (/reloc/person/…, /reloc/client/…) : 붙여넣기 분류, 유의사항 고정, 인수인계 보고서, 엑셀
"""
import csv
import io
from datetime import date, datetime, timedelta

from flask import Blueprint, Response, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user

from ..extensions import db
from ..models import (
    AGENCY_KINDS, CHANNELS, DOC_CHECKS, DOC_REVIEW_STATUS, NOTE_TYPES, RELOC_PHASE_CODES, RELOC_PHASES, REQUESTERS,
    HOUSING_CATEGORIES, HOUSING_STATUS,
    Agency, Client, DeadlineCheck, Employee, HousingPreset, HousingReq, PackageSend, PackageTemplate, PersonNote, User, housing_presets, housing_summary,
)
from ..utils import admin_required, parse_date
from . import engine, packages, records
from .rules import ALERT_DAYS, BASE_FIELDS, BASE_FIELD_NAMES, KIND_LABELS, RULES

bp = Blueprint("reloc", __name__, url_prefix="/reloc")


@bp.context_processor
def _ctx():
    return {"phase_label": engine.phase_label, "KIND_LABELS": KIND_LABELS, "BASE_FIELDS": BASE_FIELDS,
            "DOC_REVIEW_STATUS": DOC_REVIEW_STATUS, "AGENCY_KINDS": AGENCY_KINDS, "ALERT_DAYS": ALERT_DAYS,
            "RELOC_PHASE_CODES": RELOC_PHASE_CODES, "HOUSING_CATEGORIES": HOUSING_CATEGORIES,
            "housing_presets": housing_presets, "HOUSING_STATUS": HOUSING_STATUS, "housing_summary": housing_summary}


def _people(scope=None, client_id=None):
    q = Employee.query.filter_by(is_active=True, direction="inbound")
    if scope == "mine":
        q = q.filter_by(manager_id=current_user.id)
    if client_id:
        q = q.filter_by(client_id=client_id)
    return q.order_by(Employee.name_ko).all()


def _emp(emp_id):
    emp = db.get_or_404(Employee, emp_id)
    if not emp.reloc_phase:
        emp.reloc_phase = engine.infer_phase(emp)
    return emp


# ===================================================================== ① 기한 대시보드
@bp.route("/")
@admin_required
def index():
    mine = Employee.query.filter_by(is_active=True, direction="inbound", manager_id=current_user.id).count()
    scope = request.args.get("scope") or ("mine" if mine else "all")
    client_id = request.args.get("client", type=int)
    emps = _people(scope, client_id)
    for e in emps:
        if not e.reloc_phase:
            e.reloc_phase = engine.infer_phase(e)
    rows, summary, alerts = engine.board(emps)
    if engine.generate_alerts(alerts):
        pass
    db.session.commit()
    total_people = len(rows)
    flt = request.args.get("f", "")
    if flt in ("today", "week", "overdue", "confirm"):
        rows = [r for r in rows if r["flags"][flt]]
    q = (request.args.get("q") or "").strip()
    if q:
        rows = [r for r in rows if q.lower() in f"{r['emp'].name_ko} {r['emp'].name_en or ''} {r['emp'].emp_no}".lower()]
    # 단계 필터 (숫자는 단계 필터 전 기준)
    phase_counts = {code: 0 for code, _, _ in RELOC_PHASES}
    for r in rows:
        phase_counts[r["phase"]] = phase_counts.get(r["phase"], 0) + 1
    ph = request.args.get("ph", "")
    if ph in phase_counts:
        rows = [r for r in rows if r["phase"] == ph]
    # 급한 정도별 묶음: 다음 기한 기준
    bands = [("late", "지연", "기한이 지났는데 처리 안 됨"), ("soon", "7일 이내", "이번 주 안에 처리"),
             ("month", "30일 이내", "이번 달 안에 준비"), ("later", "여유", "30일 넘게 남음"), ("none", "기한 없음", "열린 기한이 없거나 기준일 미입력")]
    grouped = {k: [] for k, _, _ in bands}
    for r in rows:
        dl = r["next"].days_left if r["next"] else None
        k = "none" if dl is None else "late" if dl < 0 else "soon" if dl <= 7 else "month" if dl <= 30 else "later"
        grouped[k].append(r)
    pending_docs = [p for p in PackageSend.query.filter_by(status="sent").all() if p.doc_counts.get("pending")]
    today = date.today()
    axis = {"start": today - timedelta(days=30), "end": today + timedelta(days=180)}
    axis["span"] = (axis["end"] - axis["start"]).days
    months = []
    m = date(axis["start"].year, axis["start"].month, 1)
    while m <= axis["end"]:
        if m >= axis["start"]:
            months.append((m, (m - axis["start"]).days / axis["span"] * 100))
        m = date(m.year + (m.month // 12), m.month % 12 + 1, 1)
    return render_template(
        "reloc/index.html", rows=rows, summary=summary, alerts=alerts, today_text=engine.today_text(alerts), flt=flt,
        scope=scope, mine=mine, clients=Client.query.filter_by(is_active=True).order_by(Client.name).all(),
        client_id=client_id, q=q, axis=axis, months=months, pending_docs=pending_docs,
        selected=request.args.get("emp", type=int), phases=RELOC_PHASES, bands=bands, grouped=grouped,
        total_people=total_people, phase_counts=phase_counts, ph=ph)


def _panel(emp, msg=None):
    items = engine.deadlines_for(emp)
    cur = engine.current_phase(emp)
    phase_groups = [(code, label, engine.phase_items(emp, code, items)) for code, label, _ in RELOC_PHASES]
    cautions = (PersonNote.query.filter_by(employee_id=emp.id, note_type="caution", status="open")
                .order_by(PersonNote.noted_on.desc()).all())
    reqs = (PersonNote.query.filter_by(employee_id=emp.id, note_type="request", status="open")
            .order_by(PersonNote.noted_on.desc()).all())
    nexts = (PersonNote.query.filter_by(employee_id=emp.id, note_type="next", status="open")
             .order_by(PersonNote.due_date.is_(None), PersonNote.due_date).all())
    sends = PackageSend.query.filter_by(employee_id=emp.id).order_by(PackageSend.sent_at.desc()).limit(3).all()
    return render_template("reloc/_panel.html", emp=emp, cur=cur, phase_groups=phase_groups, cautions=cautions,
                           reqs=reqs, nexts=nexts, sends=sends, msg=msg,
                           client_reqs=[n for n in (emp.client.open_notes if emp.client else []) if n.importance in ("critical", "high")][:3],
                           templates=PackageTemplate.query.filter_by(is_active=True).order_by(PackageTemplate.order_no).all())


@bp.route("/panel/<int:emp_id>")
@admin_required
def panel(emp_id):
    emp = _emp(emp_id)
    db.session.commit()
    return _panel(emp)


def _after(emp, msg):
    if request.headers.get("X-Requested-With") == "fetch":
        return _panel(emp, msg)
    flash(msg, "success")
    return redirect(url_for("reloc.index", emp=emp.id))


@bp.route("/emp/<int:emp_id>/dates", methods=["POST"])
@admin_required
def update_dates(emp_id):
    """입력은 날짜만: 기준일을 바꾸면 모든 기한이 다시 계산된다."""
    emp = _emp(emp_id)
    changed = []
    for field in BASE_FIELD_NAMES:
        if field not in request.form:
            continue
        new = parse_date(request.form.get(field))
        if field in ("visa_expiry",) and not new:
            continue  # 필수 칸은 비울 수 없다
        if getattr(emp, field) != new:
            setattr(emp, field, new)
            changed.append(field)
    phase = request.form.get("reloc_phase")
    if phase in RELOC_PHASE_CODES and phase != emp.reloc_phase:
        emp.reloc_phase = phase
        changed.append("reloc_phase")
    db.session.commit()
    labels = dict((f, lbl) for f, lbl, _ in BASE_FIELDS)
    msg = ("저장했습니다. 기한을 다시 계산했습니다: " + ", ".join(labels.get(c, "단계") for c in changed)) if changed else "바뀐 내용이 없습니다."
    return _after(emp, msg)


@bp.route("/emp/<int:emp_id>/deadline/<code>", methods=["POST"])
@admin_required
def deadline_status(emp_id, code):
    emp = _emp(emp_id)
    status = request.form.get("status")
    if status not in ("confirmed", "done", "draft"):
        abort(400)
    chk = engine.set_status(emp, code, status, current_user)
    if not chk:
        abort(404)
    if request.form.get("memo") is not None:
        chk.memo = request.form.get("memo") or None
    db.session.flush()
    moved = engine.maybe_advance(emp) if status == "done" else None
    db.session.commit()
    msg = {"confirmed": "날짜와 근거를 확인했습니다.", "done": "처리 완료로 표시했습니다.", "draft": "초안으로 되돌렸습니다."}[status]
    if moved:
        msg += f" 이 단계 일을 모두 마쳐 '{engine.phase_label(moved)}' 단계를 열었습니다."
    return _after(emp, msg)


@bp.route("/today.txt")
@admin_required
def today_txt():
    _, _, alerts = engine.board(_people(request.args.get("scope")))
    return Response(engine.today_text(alerts), mimetype="text/plain; charset=utf-8")


# ===================================================================== ② 안내 묶음
@bp.route("/packages")
@admin_required
def packages_home():
    status = request.args.get("status", "")
    q = PackageSend.query.order_by(PackageSend.sent_at.desc())
    sends = q.limit(200).all()
    if status == "pending":
        sends = [s for s in sends if s.doc_counts.get("pending")]
    elif status == "rework":
        sends = [s for s in sends if s.doc_counts.get("rework")]
    tpls = PackageTemplate.query.filter_by(is_active=True).order_by(PackageTemplate.order_no).all()
    return render_template("reloc/packages.html", sends=sends, tpls=tpls, status=status,
                           people=_people(), DOC_CHECKS=DOC_CHECKS)


@bp.route("/package/<int:emp_id>")
@admin_required
def package(emp_id):
    emp = _emp(emp_id)
    tpls = PackageTemplate.query.filter_by(is_active=True).order_by(PackageTemplate.order_no).all()
    code = request.args.get("t") or (tpls[0].code if tpls else None)
    tpl = next((t for t in tpls if t.code == code), None)
    if not tpl:
        abort(404)
    lang = request.args.get("lang") if request.args.get("lang") in ("ko", "en", "both") else packages.preferred_lang(emp)
    pkg = packages.build(emp, tpl, lang)
    return render_template("reloc/package.html", emp=emp, tpls=tpls, tpl=tpl, pkg=pkg, lang=lang,
                           preferred=packages.preferred_lang(emp), people=_people())


@bp.route("/package/<int:emp_id>/send", methods=["POST"])
@admin_required
def package_send(emp_id):
    """담당자가 미리보기를 확인한 뒤에만 기록된다 (실제 메일은 담당자가 복사·메일 앱으로 보낸다)."""
    emp = _emp(emp_id)
    tpl = PackageTemplate.query.filter_by(code=request.form.get("template")).first_or_404()
    if not request.form.get("confirm"):
        flash("내용을 확인했다는 체크가 필요합니다.", "warning")
        return redirect(url_for("reloc.package", emp_id=emp.id, t=tpl.code, lang=request.form.get("lang")))
    docs = [{"name": n.strip(), "status": "pending", "reason": "", "checks": []}
            for n in request.form.getlist("docs") if n.strip()]
    send = PackageSend(employee_id=emp.id, template_code=tpl.code, title=f"{tpl.title} · {emp.name_ko}",
                       language=request.form.get("lang", "ko"), recipient=request.form.get("recipient", "").strip(),
                       channel=request.form.get("channel", "email"), subject=request.form.get("subject", "").strip(),
                       body=request.form.get("body", ""), docs=docs, sent_by=current_user.id, sent_at=datetime.now())
    db.session.add(send)
    db.session.add(PersonNote(employee_id=emp.id, note_type="history", requester="manager",
                              channel=send.channel if send.channel in CHANNELS else "email",
                              content=f"안내 묶음 발송: {tpl.title} ({send.recipient or '수신자 미기재'})",
                              created_by=current_user.id, source="rule"))
    db.session.commit()
    flash("발송 기록을 남겼습니다. 서류가 돌아오면 원본과 대조해 확인 완료·보완 요청을 표시하세요.", "success")
    return redirect(url_for("reloc.send_detail", sid=send.id))


# ---------------------------------------------------------------- 집 계약: 직원별 집·인테리어 요구사항
def _housing_back(emp):
    nxt = request.form.get("next") or ""
    if nxt.startswith("/reloc/"):
        return redirect(nxt + "#housing")
    return redirect(url_for("reloc.package", emp_id=emp.id, t="HOUSING") + "#housing")


def _won(v):
    v = (v or "").replace(",", "").replace("원", "").strip()
    return int(v) if v.isdigit() else None


@bp.route("/person/<int:emp_id>/housing", methods=["POST"])
@admin_required
def housing_add(emp_id):
    """요구사항 추가: 직접 입력 1건 또는 자주 쓰는 항목(여러 개) 한 번에"""
    emp = _emp(emp_id)
    cat = request.form.get("category") if request.form.get("category") in HOUSING_CATEGORIES else "other"
    must = request.form.get("must", "1") == "1"
    have = {r.content for r in emp.housing_reqs}
    presets = {p.content: p.category for p in HousingPreset.query.filter_by(is_active=True)}
    items = [x.strip() for x in request.form.getlist("preset") if x.strip()]
    if request.form.get("content", "").strip():
        items.append(request.form["content"].strip()[:200])
    added = 0
    for text in items:
        if text in have:
            continue
        pcat = presets.get(text, cat)
        db.session.add(HousingReq(employee_id=emp.id, category=pcat, content=text, must=must,
                                  cost=_won(request.form.get("cost")) if len(items) == 1 else None,
                                  payer=request.form.get("payer") if request.form.get("payer") in ("company", "self") else "company",
                                  created_by=current_user.id))
        have.add(text)
        added += 1
    db.session.commit()
    flash(f"집 요구사항 {added}건을 추가했습니다." if added else "추가할 새 항목이 없습니다.", "success" if added else "info")
    return _housing_back(emp)


@bp.route("/housing/<int:rid>", methods=["POST"])
@admin_required
def housing_update(rid):
    """상태(확인 전/충족/불가)·필수·메모·비용 변경. fetch 요청이면 요약 JSON 을 돌려준다."""
    r = db.get_or_404(HousingReq, rid)
    f = request.form
    if f.get("delete"):
        emp = r.employee
        db.session.delete(r)
        db.session.commit()
        if request.headers.get("X-Requested-With") == "fetch":
            return {"ok": True, "deleted": True, "summary": housing_summary(emp)}
        flash("항목을 지웠습니다.", "success")
        return _housing_back(emp)
    if f.get("status") in HOUSING_STATUS:
        r.status = f["status"]
        r.checked_by, r.checked_at = (None, None) if r.status == "pending" else (current_user.id, datetime.now())
    if "memo" in f:
        r.memo = f.get("memo", "").strip()[:300] or None
    if "must" in f:
        r.must = f.get("must") == "1"
    if "cost" in f:
        r.cost = _won(f.get("cost"))
    if f.get("payer") in ("company", "self"):
        r.payer = f["payer"]
    if f.get("content", "").strip():
        r.content = f["content"].strip()[:200]
    if f.get("category") in HOUSING_CATEGORIES:
        r.category = f["category"]
    db.session.commit()
    if request.headers.get("X-Requested-With") == "fetch":
        return {"ok": True, "status": r.status, "summary": housing_summary(r.employee),
                "checked": f"{r.checker.name if r.checker else ''} {r.checked_at:%m-%d %H:%M}" if r.checked_at else ""}
    return _housing_back(r.employee)


@bp.route("/housing/presets", methods=["GET", "POST"])
@admin_required
def housing_presets_page():
    """자주 쓰는 집 요구사항 관리: 추가 · 이름/분류/순서 수정 · 숨김 · 삭제"""
    if request.method == "POST":
        f = request.form
        act = f.get("action")
        if act == "add":
            cat = f.get("category") if f.get("category") in HOUSING_CATEGORIES else "other"
            names = [x.strip()[:200] for x in f.get("content", "").replace("\r", "").split("\n") if x.strip()]
            have = {p.content for p in HousingPreset.query.filter_by(category=cat)}
            last = db.session.query(db.func.max(HousingPreset.order_no)).scalar() or 0
            n = 0
            for name in names:
                if name not in have:
                    n += 1
                    db.session.add(HousingPreset(category=cat, content=name, order_no=last + n))
            db.session.commit()
            flash(f"{n}개 항목을 추가했습니다." if n else "이미 있는 항목입니다.", "success" if n else "info")
        else:
            p = db.get_or_404(HousingPreset, f.get("id", type=int))
            if act == "delete":
                db.session.delete(p)
                flash(f"'{p.content}' 항목을 지웠습니다. 이미 직원에게 추가된 요구사항은 그대로 남습니다.", "success")
            elif act == "toggle":
                p.is_active = not p.is_active
            elif act in ("up", "down"):
                same = HousingPreset.query.filter_by(category=p.category).order_by(HousingPreset.order_no, HousingPreset.id).all()
                i = same.index(p)
                j = i - 1 if act == "up" else i + 1
                if 0 <= j < len(same):
                    for k, x in enumerate(same):
                        x.order_no = k
                    same[i].order_no, same[j].order_no = j, i
            elif act == "save":
                if f.get("content", "").strip():
                    p.content = f["content"].strip()[:200]
                if f.get("category") in HOUSING_CATEGORIES:
                    p.category = f["category"]
                flash("저장했습니다.", "success")
            db.session.commit()
        return redirect(url_for("reloc.housing_presets_page", _anchor=f"cat-{f.get('category') or ''}"))
    rows = {k: [] for k in HOUSING_CATEGORIES}
    for p in HousingPreset.query.order_by(HousingPreset.order_no, HousingPreset.id):
        rows.setdefault(p.category, []).append(p)
    used = dict(db.session.query(HousingReq.content, db.func.count(HousingReq.id)).group_by(HousingReq.content).all())
    return render_template("reloc/housing_presets.html", rows=rows, used=used)


@bp.route("/sends/<int:sid>")
@admin_required
def send_detail(sid):
    send = db.get_or_404(PackageSend, sid)
    return render_template("reloc/send.html", send=send, DOC_CHECKS=DOC_CHECKS)


@bp.route("/sends/<int:sid>/doc/<int:idx>", methods=["POST"])
@admin_required
def doc_review(sid, idx):
    """돌아온 서류 대조: 이름 표기·유효기간·사진 규격·서명 확인 → 확인 완료 / 보완 요청(사유)"""
    send = db.get_or_404(PackageSend, sid)
    docs = [dict(d) for d in (send.docs or [])]
    if idx >= len(docs):
        abort(404)
    status = request.form.get("status")
    if status not in DOC_REVIEW_STATUS:
        abort(400)
    reason = (request.form.get("reason") or "").strip()
    if status == "rework" and not reason:
        flash("보완 요청에는 사유가 필요합니다.", "warning")
        return redirect(url_for("reloc.send_detail", sid=sid))
    docs[idx].update(status=status, reason=reason if status == "rework" else "",
                     checks=request.form.getlist("checks"), checked_by=current_user.display_name,
                     checked_at=datetime.now().strftime("%Y-%m-%d %H:%M"))
    send.docs = docs
    if docs and all(d["status"] == "ok" for d in docs):
        send.status = "closed"
    elif send.status == "closed":
        send.status = "sent"
    if status == "rework":
        db.session.add(PersonNote(employee_id=send.employee_id, note_type="next", requester="manager", channel="memo",
                                  content=f"서류 보완 요청: {docs[idx]['name']} — {reason}", created_by=current_user.id,
                                  source="rule", due_date=date.today() + timedelta(days=3)))
    db.session.commit()
    flash(f"{docs[idx]['name']}: {DOC_REVIEW_STATUS[status]}", "success")
    return redirect(url_for("reloc.send_detail", sid=sid))


@bp.route("/templates", methods=["GET", "POST"])
@admin_required
def templates():
    if request.method == "POST":
        tpl = db.get_or_404(PackageTemplate, request.form.get("id", type=int))
        tpl.title = request.form.get("title") or tpl.title
        tpl.title_en = request.form.get("title_en")
        tpl.guide_ko = request.form.get("guide_ko")
        tpl.guide_en = request.form.get("guide_en")
        docs = []
        for line in (request.form.get("docs") or "").splitlines():
            if line.strip():
                ko, _, en = line.partition("|")
                docs.append({"ko": ko.strip(), "en": en.strip() or ko.strip()})
        tpl.docs = docs
        db.session.commit()
        flash(f"'{tpl.title}' 템플릿을 저장했습니다.", "success")
        return redirect(url_for("reloc.templates", t=tpl.id))
    tpls = PackageTemplate.query.order_by(PackageTemplate.order_no).all()
    return render_template("reloc/templates.html", tpls=tpls, sel=request.args.get("t", type=int) or (tpls[0].id if tpls else None),
                           rules={r.code: r for r in RULES})


@bp.route("/agencies", methods=["GET", "POST"])
@admin_required
def agencies():
    if request.method == "POST":
        aid = request.form.get("id", type=int)
        a = db.get_or_404(Agency, aid) if aid else Agency()
        if request.form.get("delete") and aid:
            db.session.delete(a)
            db.session.commit()
            flash("기관을 삭제했습니다.", "success")
            return redirect(url_for("reloc.agencies"))
        for f in ("kind", "name", "name_en", "region", "address", "phone", "booking", "prep"):
            setattr(a, f, (request.form.get(f) or "").strip() or None)
        a.kind = a.kind if a.kind in AGENCY_KINDS else "other"
        a.client_id = request.form.get("client_id", type=int) or None
        if not a.name:
            flash("기관 이름을 입력하세요.", "warning")
            return redirect(url_for("reloc.agencies"))
        if not aid:
            db.session.add(a)
        db.session.commit()
        flash("기관 정보를 저장했습니다.", "success")
        return redirect(url_for("reloc.agencies"))
    return render_template("reloc/agencies.html", agencies=Agency.query.order_by(Agency.kind, Agency.name).all(),
                           clients=Client.query.order_by(Client.name).all())


# ===================================================================== ③ 기록 카드
@bp.route("/cards")
@admin_required
def cards():
    emps = _people(request.args.get("scope"))
    q = (request.args.get("q") or "").strip()
    if q:
        emps = [e for e in emps if q.lower() in f"{e.name_ko} {e.name_en or ''} {e.emp_no} {e.nationality}".lower()]
    notes = PersonNote.query.filter(PersonNote.employee_id.in_([e.id for e in emps] or [0])).all()
    stats = {}
    for n in notes:
        s = stats.setdefault(n.employee_id, {"caution": 0, "request": 0, "next": 0, "last": None})
        if n.status == "open" and n.note_type in s:
            s[n.note_type] += 1
        s["last"] = max(filter(None, [s["last"], n.noted_on]))
    clients = Client.query.filter_by(is_active=True).order_by(Client.name).all()
    rows, _, _ = engine.board(emps)  # 가장 급한 사람이 앞
    nxt = {r["emp"].id: r["next"] for r in rows}
    groups = {}
    for r in rows:
        e = r["emp"]
        groups.setdefault(e.client.name if e.client else "고객사 없음", []).append(e)
    groups = sorted(groups.items(), key=lambda kv: (kv[0] == "고객사 없음", kv[0]))
    return render_template("reloc/cards.html", emps=emps, stats=stats, clients=clients, q=q, groups=groups, nxt=nxt)


@bp.route("/person/<int:emp_id>")
@admin_required
def person(emp_id):
    emp = _emp(emp_id)
    notes = (PersonNote.query.filter_by(employee_id=emp.id)
             .order_by(PersonNote.noted_on.desc(), PersonNote.id.desc()).all())
    db.session.commit()
    return render_template("reloc/person.html", emp=emp, notes=notes,
                           cautions=[n for n in notes if n.note_type == "caution" and n.status == "open"],
                           deadlines=engine.open_items(emp)[:6],
                           sends=PackageSend.query.filter_by(employee_id=emp.id).order_by(PackageSend.sent_at.desc()).all())


@bp.route("/person/<int:emp_id>/note", methods=["POST"])
@admin_required
def note_add(emp_id):
    emp = _emp(emp_id)
    content = (request.form.get("content") or "").strip()
    t = request.form.get("note_type")
    if not content or t not in NOTE_TYPES:
        flash("분류와 내용을 입력하세요.", "warning")
    else:
        db.session.add(PersonNote(employee_id=emp.id, note_type=t, content=content,
                                  requester=request.form.get("requester") if request.form.get("requester") in REQUESTERS else None,
                                  channel=request.form.get("channel") if request.form.get("channel") in CHANNELS else None,
                                  noted_on=parse_date(request.form.get("noted_on")) or date.today(),
                                  due_date=parse_date(request.form.get("due_date")), created_by=current_user.id))
        db.session.commit()
        flash("기록을 저장했습니다.", "success")
    return redirect(request.form.get("next") or url_for("reloc.person", emp_id=emp.id))


@bp.route("/note/<int:nid>", methods=["POST"])
@admin_required
def note_update(nid):
    n = db.get_or_404(PersonNote, nid)
    action = request.form.get("action")
    if action == "delete":
        db.session.delete(n)
        msg = "기록을 삭제했습니다."
    elif action == "toggle":
        n.status = "open" if n.status == "done" else "done"
        msg = "상태를 바꿨습니다."
    else:
        t = request.form.get("note_type")
        if t in NOTE_TYPES:
            n.note_type = t
        if request.form.get("content"):
            n.content = request.form["content"].strip()
        msg = "기록을 고쳤습니다."
    db.session.commit()
    if request.headers.get("X-Requested-With") == "fetch":
        return _panel(_emp(n.employee_id) if action != "delete" else db.session.get(Employee, n.employee_id), msg)
    flash(msg, "success")
    return redirect(request.form.get("next") or url_for("reloc.person", emp_id=n.employee_id))


@bp.route("/person/<int:emp_id>/classify", methods=["GET", "POST"])
@admin_required
def classify(emp_id):
    """붙여 넣기 → (AI 또는 규칙) 분류 초안 → 담당자 수정 → 저장"""
    emp = _emp(emp_id)
    text = request.form.get("text", "")
    rows, method, prefs = [], None, {}
    if request.method == "POST" and request.form.get("step") == "save":
        n = 0
        for i in range(int(request.form.get("count", 0))):
            if not request.form.get(f"keep_{i}"):
                continue
            t = request.form.get(f"type_{i}")
            content = (request.form.get(f"content_{i}") or "").strip()
            if t not in NOTE_TYPES or not content:
                continue
            db.session.add(PersonNote(
                employee_id=emp.id, note_type=t, content=content,
                requester=request.form.get(f"req_{i}") if request.form.get(f"req_{i}") in REQUESTERS else None,
                channel=request.form.get("channel") if request.form.get("channel") in CHANNELS else None,
                noted_on=parse_date(request.form.get("noted_on")) or date.today(),
                due_date=parse_date(request.form.get(f"due_{i}")), created_by=current_user.id,
                source=request.form.get("method") or "rule"))
            n += 1
        applied = []
        if request.form.get("apply_language") in ("ko", "en"):
            emp.language = request.form["apply_language"]
            applied.append("안내 언어")
        if request.form.get("apply_channel") in CHANNELS:
            emp.contact_channel = request.form["apply_channel"]
            applied.append("연락 수단")
        db.session.commit()
        flash(f"{n}건을 저장했습니다." + (f" 사람 카드에 {', '.join(applied)} 선호를 반영했습니다." if applied else ""), "success")
        return redirect(url_for("reloc.person", emp_id=emp.id))
    if request.method == "POST" and text.strip():
        rows, method = records.classify(text)
        prefs = records.detect_preferences(text)
    return render_template("reloc/classify.html", emp=emp, text=text, rows=rows, method=method, prefs=prefs,
                           channel=records.detect_channel(text) if text else "memo")


@bp.route("/client/<int:cid>", methods=["GET", "POST"])
@admin_required
def client_card(cid):
    c = db.get_or_404(Client, cid)
    if request.method == "POST":
        c.visa_notice_days = request.form.get("visa_notice_days", type=int)
        c.housing_limit = request.form.get("housing_limit", type=int)
        c.cost_policy = (request.form.get("cost_policy") or "").strip() or None
        db.session.commit()
        flash("고객사 요건을 저장했습니다. 기한 계산과 안내 묶음에 바로 반영됩니다.", "success")
        return redirect(url_for("reloc.client_card", cid=c.id))
    emps = [e for e in c.employees if e.is_active and e.direction == "inbound"]
    return render_template("reloc/client.html", c=c, emps=emps,
                           agencies=Agency.query.filter_by(client_id=c.id).all())


@bp.route("/handover")
@bp.route("/handover/<int:emp_id>")
@admin_required
def handover(emp_id=None):
    """한 장짜리 인수인계 보고서 (인쇄용). 사람을 고르지 않으면 담당자 전원"""
    if emp_id:
        emps = [_emp(emp_id)]
    else:
        mid = request.args.get("manager", type=int) or current_user.id
        emps = Employee.query.filter_by(is_active=True, direction="inbound", manager_id=mid).order_by(Employee.name_ko).all()
        if not emps and not request.args.get("manager"):
            emps = _people()
    data = []
    for e in emps:
        notes = PersonNote.query.filter_by(employee_id=e.id).order_by(PersonNote.noted_on.desc()).all()
        data.append({"emp": e, "phase": engine.current_phase(e), "open": engine.open_items(e)[:5],
                     "cautions": [n for n in notes if n.note_type == "caution" and n.status == "open"],
                     "requests": [n for n in notes if n.note_type == "request" and n.status == "open"],
                     "nexts": [n for n in notes if n.note_type == "next" and n.status == "open"],
                     "history": [n for n in notes if n.note_type == "history"][:3]})
    db.session.commit()
    return render_template("reloc/handover.html", data=data, now=datetime.now(),
                           managers=User.query.filter_by(role="admin").all())


# ===================================================================== 엑셀 가져오기·내보내기
XL_COLUMNS = [("emp_no", "사번"), ("name_ko", "이름"), ("client", "고객사"), ("name_en", "영문 이름"),
              ("nationality", "국적"), ("visa_type", "비자"), ("hire_date", "입사일"), ("reloc_phase", "단계"),
              ("ccvi_issue_date", "사증발급인정서 발급일"), ("visa_issue_date", "사증 발급일"),
              ("planned_entry_date", "입국 예정일"), ("entry_date", "입국일"), ("move_date", "이사일"),
              ("lease_end", "임대차 만료일"), ("visa_expiry", "체류 만료일"), ("passport_expiry", "여권 만료일"),
              ("resignation_date", "퇴사일"), ("planned_departure_date", "출국 예정일")]
XL_DATE_FIELDS = {f for f, _ in XL_COLUMNS} & BASE_FIELD_NAMES
XL_NEW_DATES = XL_DATE_FIELDS | {"hire_date"}  # 신규 등록 때 받는 날짜
XL_NEW_TEXT = ("name_ko", "name_en", "nationality", "visa_type")
XL_NEW_REQUIRED = {"name_ko": "이름", "nationality": "국적", "visa_type": "비자", "visa_expiry": "체류 만료일"}


@bp.route("/export.xlsx")
@admin_required
def export_xlsx():
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill

    wb = Workbook()
    ws = wb.active
    ws.title = "기준일"
    ws.append([lbl for _, lbl in XL_COLUMNS])
    for e in _people():
        row = []
        for f, _ in XL_COLUMNS:
            if f == "client":
                row.append(e.client.name if e.client else "")
            elif f == "reloc_phase":
                row.append(engine.phase_label(engine.current_phase(e)))
            else:
                row.append(getattr(e, f))
        ws.append(row)
    ws2 = wb.create_sheet("기한")
    ws2.append(["사번", "이름", "단계", "기한", "기한일", "D-day", "상태", "근거"])
    for e in _people():
        for d in engine.deadlines_for(e):
            if d.due:
                ws2.append([e.emp_no, e.name_ko, engine.phase_label(d.phase), d.rule.title, d.due, d.days_left,
                            {"draft": "초안", "confirmed": "확인 완료", "done": "처리 완료"}[d.status], d.rule.basis])
    ws3 = wb.create_sheet("기록 카드")
    ws3.append(["사번", "이름", "날짜", "분류", "요청자", "내용", "상태"])
    for n in PersonNote.query.order_by(PersonNote.employee_id, PersonNote.noted_on).all():
        ws3.append([n.employee.emp_no, n.employee.name_ko, n.noted_on, NOTE_TYPES.get(n.note_type),
                    REQUESTERS.get(n.requester, ""), n.content, "완료" if n.status == "done" else "진행"])
    head = PatternFill("solid", fgColor="FF6D2D")
    for sheet in (ws, ws2, ws3):
        for cell in sheet[1]:
            cell.font, cell.fill = Font(bold=True, color="FFFFFF"), head
        for col in sheet.columns:
            sheet.column_dimensions[col[0].column_letter].width = 16
            for cell in col[1:]:
                if isinstance(cell.value, date):
                    cell.number_format = "yyyy-mm-dd"
    buf = io.BytesIO()
    wb.save(buf)
    return Response(buf.getvalue(), mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f"attachment; filename=reloc_{date.today():%Y%m%d}.xlsx"})


def _read_rows(file):
    name = (file.filename or "").lower()
    raw = file.read()
    if name.endswith(".xlsx"):
        from openpyxl import load_workbook

        wb = load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
        ws = wb.worksheets[0]
        rows = [["" if v is None else v for v in r] for r in ws.iter_rows(values_only=True)]
    elif name.endswith(".csv"):
        for enc in ("utf-8-sig", "cp949"):
            try:
                text = raw.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        else:
            raise ValueError("CSV 인코딩을 읽을 수 없습니다 (UTF-8 또는 CP949).")
        rows = list(csv.reader(io.StringIO(text)))
    else:
        raise ValueError("xlsx 또는 csv 파일만 가져올 수 있습니다.")
    return rows


def _as_date(v):
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    return parse_date(str(v))


def _validate(rows):
    """형식 오류·중복 검사.

    - 등록된 사번: 기준일만 갱신
    - 등록되지 않은 사번(또는 빈 사번)에 이름이 있으면: 신규 임직원으로 등록, 처음 보는 고객사도 함께 등록
    """
    if not rows:
        return [], ["빈 파일입니다."], []
    label_to_field = {lbl: f for f, lbl in XL_COLUMNS} | {f: f for f, _ in XL_COLUMNS}
    header = [label_to_field.get(str(h).strip()) for h in rows[0]]
    if "emp_no" not in header:
        return [], ["첫 줄에 '사번' 열이 있어야 합니다. 내보내기 파일을 양식으로 쓰세요."], []
    out, errors, seen = [], [], set()
    emps = {e.emp_no: e for e in Employee.query.all()}
    known_clients = {c.name for c in Client.query.all()}
    new_clients = []
    for n, r in enumerate(rows[1:], start=2):
        rec = {h: r[i] for i, h in enumerate(header) if h and i < len(r)}
        no = str(rec.get("emp_no") or "").strip()
        name = str(rec.get("name_ko") or "").strip()
        if not no and not any(str(v).strip() for v in r):
            continue
        item = {"line": n, "emp_no": no, "emp": emps.get(no), "changes": {}, "errors": [], "new": False,
                "data": {}, "client": str(rec.get("client") or "").strip(), "client_new": False}
        if no and no in seen:
            item["errors"].append("파일 안에서 사번이 중복됨")
        elif not item["emp"]:
            if name:
                item["new"] = True
            else:
                item["errors"].append("등록되지 않은 사번 (이름을 적으면 신규 등록)")
        if no:
            seen.add(no)
        for f in (XL_NEW_DATES if item["new"] else XL_DATE_FIELDS):
            v = rec.get(f)
            if v in ("", None):
                continue
            try:
                d = _as_date(v)
            except ValueError:
                d = None
            if not d:
                item["errors"].append(f"{dict(XL_COLUMNS)[f]} 날짜 형식 오류: {v}")
                continue
            if item["new"]:
                item["data"][f] = d
            elif item["emp"] and getattr(item["emp"], f) != d:
                item["changes"][f] = (getattr(item["emp"], f), d)
        if item["new"]:
            for f in XL_NEW_TEXT:
                v = str(rec.get(f) or "").strip()
                if v:
                    item["data"][f] = v
            for f, label in XL_NEW_REQUIRED.items():
                if not item["data"].get(f):
                    item["errors"].append(f"신규 등록에 {label} 필요")
            c = item["client"]
            if c and c not in known_clients:
                item["client_new"] = True
                if not item["errors"] and c not in new_clients:
                    new_clients.append(c)
        if item["errors"]:
            errors.append(f"{n}행: " + ", ".join(item["errors"]))
        out.append(item)
    return out, errors, new_clients


@bp.route("/import", methods=["GET", "POST"])
@admin_required
def import_xlsx():
    import json

    from ..listeners import log_activity
    from ..services import create_employee, next_emp_no

    items, errors, new_clients = [], [], []
    if request.method == "POST" and request.form.get("step") == "apply":
        payload = json.loads(request.form.get("payload") or "[]")
        clients = {c.name: c for c in Client.query.all()}
        n = made_e = made_c = 0
        for row in payload:
            if row.get("new"):
                cname = (row.get("client") or "").strip()
                cid = None
                if cname:
                    c = clients.get(cname)
                    if not c:
                        c = Client(name=cname)
                        db.session.add(c)
                        db.session.flush()
                        clients[cname] = c
                        made_c += 1
                    cid = c.id
                data = {k: (parse_date(v) if k in XL_NEW_DATES else v) for k, v in row["data"].items() if v}
                data["emp_no"] = row.get("emp_no") or next_emp_no()
                if Employee.query.filter_by(emp_no=data["emp_no"]).first():
                    continue
                data.setdefault("hire_date", data.get("entry_date") or data.get("planned_entry_date") or date.today())
                data.update(client_id=cid, manager_id=current_user.id, direction="inbound")
                create_employee(data)
                db.session.flush()
                made_e += 1
                continue
            e = Employee.query.filter_by(emp_no=row["emp_no"]).first()
            if not e:
                continue
            for f, v in row["changes"].items():
                if f in XL_DATE_FIELDS:
                    setattr(e, f, parse_date(v))
            n += 1
        parts = []
        if made_e:
            parts.append(f"신규 임직원 {made_e}명")
        if made_c:
            parts.append(f"새 고객사 {made_c}곳")
        if n:
            parts.append(f"기준일 갱신 {n}명")
        if made_e or made_c:
            log_activity("import", "엑셀 가져오기: " + " · ".join(parts))
        db.session.commit()
        flash(f"{' · '.join(parts) or '변경 없음'} 반영했습니다. 기한을 자동으로 계산했습니다.", "success")
        return redirect(url_for("reloc.index"))
    payload = []
    if request.method == "POST":
        f = request.files.get("file")
        if not f or not f.filename:
            errors = ["파일을 고르세요."]
        else:
            try:
                items, errors, new_clients = _validate(_read_rows(f))
            except Exception as e:  # noqa: BLE001
                errors = [f"파일을 읽지 못했습니다: {e}"]
        for i in items:
            if i["errors"]:
                continue
            if i["new"]:
                payload.append({"new": 1, "emp_no": i["emp_no"], "client": i["client"],
                                "data": {k: (v.isoformat() if isinstance(v, date) else v) for k, v in i["data"].items()}})
            elif i["changes"]:
                payload.append({"emp_no": i["emp_no"],
                                "changes": {k: v[1].isoformat() for k, v in i["changes"].items()}})
    n_new = sum(1 for p in payload if p.get("new"))
    return render_template("reloc/import.html", items=items, errors=errors, payload=payload, new_clients=new_clients,
                           n_new=n_new, n_upd=len(payload) - n_new, labels=dict(XL_COLUMNS))
