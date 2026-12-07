"""법령·규제, 플레이북, 상황 발생 → 해결 방안·업무 처리 경로."""
from datetime import date

from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user

from ..ai import get_advisor
from ..extensions import db
from ..listeners import log_activity
from ..models import (
    SITUATION_TYPES, VISA_TYPES, Case, ChecklistTemplate, Employee, LifecycleStage, Law, Playbook, Situation,
)
from ..services import group_by_half, group_by_keyword, law_keywords, notify, apply_playbook, find_affected_by_law, laws_for_situation, mark_review_for_law, search_cases
from ..utils import admin_required, parse_date
from .collector import get_collector

bp = Blueprint("laws", __name__)


def _scope_options():
    stages = [(s.code, s.name_ko) for s in LifecycleStage.query.order_by(LifecycleStage.order_no)]
    return stages + list(SITUATION_TYPES.items())


# ================================================================ 법령
@bp.route("/laws")
@admin_required
def laws():
    q = Law.query
    a = request.args
    if a.get("q"):
        like = f"%{a['q']}%"
        q = q.filter(db.or_(Law.name.ilike(like), Law.summary.ilike(like), Law.article.ilike(like)))
    if a.get("name"):
        q = q.filter(Law.name == a["name"])
    rows = q.all()
    if a.get("visa"):
        rows = [l for l in rows if a["visa"] in (l.affected_visas or [])]
    rows.sort(key=lambda l: (l.change_date or date.min, l.id), reverse=True)
    all_keywords = group_by_keyword(rows, law_keywords)
    kw = a.get("kw")
    if kw:
        rows = [l for l in rows if kw in law_keywords(l)]
    view = a.get("view") if a.get("view") in ("period", "keyword") else "period"
    from datetime import timedelta

    from flask_login import current_user

    from ..models import Notification, NotificationRead

    read = db.session.query(NotificationRead.notification_id).filter(NotificationRead.user_id == current_user.id)
    new_ids = {n.ref_id for n in Notification.query.filter(Notification.ref_type == "law", ~Notification.id.in_(read))}
    cut = date.today() - timedelta(days=183)
    stats = {"total": len(rows), "recent": sum(1 for l in rows if l.amended_on and l.amended_on >= cut),
             "new": len(new_ids & {l.id for l in rows}),
             "review": ChecklistTemplate.query.filter_by(needs_review=True).count() + Playbook.query.filter_by(needs_review=True).count()}
    names = [r[0] for r in db.session.query(Law.name).distinct().order_by(Law.name)]
    return render_template("laws/index.html", laws=rows, periods=group_by_half(rows, lambda l: l.change_date),
                           keywords=group_by_keyword(rows, law_keywords), all_keywords=all_keywords[:24], kw=kw,
                           view=view, new_ids=new_ids, stats=stats, names=names, visas=VISA_TYPES, args=a)


@bp.route("/laws/new", methods=["GET", "POST"])
@bp.route("/laws/<int:law_id>/edit", methods=["GET", "POST"])
@admin_required
def law_form(law_id=None):
    law = db.get_or_404(Law, law_id) if law_id else None
    if request.method == "POST":
        f = request.form
        if not f.get("name"):
            flash("법령명은 필수입니다.", "danger")
            return redirect(request.url)
        try:
            enforced = parse_date(f.get("enforced_on"))
            amended = parse_date(f.get("amended_on"))
        except ValueError as e:
            flash(str(e), "danger")
            return redirect(request.url)
        l = law or Law()
        amended_changed = law is not None and amended and amended != law.amended_on
        summary_changed = law is not None and f.get("summary", "").strip() != (law.summary or "")
        l.name = f["name"].strip()
        l.article = f.get("article", "").strip()
        l.summary = f.get("summary", "").strip()
        l.enforced_on = enforced
        l.amended_on = amended
        l.source_url = f.get("source_url", "").strip()
        l.deadline_rule = f.get("deadline_rule", "").strip()
        l.affected_visas = f.getlist("affected_visas")
        l.affected_stages = f.getlist("affected_stages")
        l.keywords = [k.strip().lstrip("#") for k in f.get("keywords", "").replace("#", ",").split(",") if k.strip()]
        if not law:
            db.session.add(l)
        db.session.flush()
        if amended_changed or summary_changed or (not law and amended):
            notify("law_amended" if law else "law_new",
                   f"{'법령 개정' if law else '새 법령·규제'}: {l.full_name}", body=l.summary,
                   link=url_for("laws.law_detail", law_id=l.id), ref_type="law", ref_id=l.id)
            tpls, pbs = mark_review_for_law(l)
            flash(f"법령 개정 반영: 체크리스트 템플릿 {len(tpls)}건, 플레이북 {len(pbs)}건을 '검토 필요'로 표시했습니다.", "warning")
        db.session.commit()
        flash("법령을 저장했습니다.", "success")
        return redirect(url_for("laws.law_detail", law_id=l.id))
    return render_template("laws/form.html", law=law, visas=VISA_TYPES, scopes=_scope_options())


@bp.route("/laws/<int:law_id>")
@admin_required
def law_detail(law_id):
    law = db.get_or_404(Law, law_id)
    tpls, pbs = find_affected_by_law(law)
    cases = Case.query.filter(Case.laws.any(id=law.id)).order_by(Case.occurred_on.desc()).all()
    return render_template("laws/detail.html", law=law, tpls=tpls, pbs=pbs, cases=cases, scopes=dict(_scope_options()))


@bp.route("/laws/review")
@admin_required
def review():
    tpls = ChecklistTemplate.query.filter_by(needs_review=True).all()
    pbs = Playbook.query.filter_by(needs_review=True).all()
    return render_template("laws/review.html", tpls=tpls, pbs=pbs)


@bp.route("/laws/collect", methods=["POST"])
@admin_required
def collect():
    collector = get_collector()
    laws = Law.query.all()
    updates = collector.fetch_updates(laws)
    for u in updates:
        law = db.session.get(Law, u["law_id"])
        if law:
            law.amended_on = u["amended_on"]
            mark_review_for_law(law)
            notify("law_amended", f"법령 개정: {law.full_name}", body=law.summary,
                   link=url_for("laws.law_detail", law_id=law.id), ref_type="law", ref_id=law.id)
    log_activity("law_collect", f"법령 수집 실행({collector.name}): 개정 {len(updates)}건")
    db.session.commit()
    if collector.name == "mock":
        flash("LAW_API_OC 가 설정되지 않아 Mock 수집기로 실행했습니다 (변경 0건). README 의 법령 API 연동 방법을 참고하세요.", "info")
    else:
        flash(f"법령 수집 완료: 개정 {len(updates)}건", "success")
    return redirect(url_for("laws.laws"))


# ================================================================ 플레이북
@bp.route("/playbooks")
@admin_required
def playbooks():
    return render_template("laws/playbooks.html", playbooks=Playbook.query.order_by(Playbook.id).all())


def _parse_steps(text):
    steps = []
    for n, line in enumerate([l for l in text.splitlines() if l.strip()], start=1):
        parts = [p.strip() for p in line.split("|")]
        parts += [""] * (5 - len(parts))
        title, desc, offset, duration, docs = parts[:5]
        steps.append({"order": n, "title": title, "description": desc,
                      "offset_days": int(offset) if offset.lstrip("-").isdigit() else 0,
                      "duration_days": int(duration) if duration.isdigit() else 3,
                      "docs": [d.strip() for d in docs.split(";") if d.strip()]})
    return steps


def _steps_text(steps):
    return "\n".join(f"{s['title']} | {s.get('description', '')} | {s.get('offset_days', 0)} | "
                     f"{s.get('duration_days', 3)} | {';'.join(s.get('docs') or [])}" for s in steps or [])


def _parse_contacts(text):
    out = []
    for line in [l for l in text.splitlines() if l.strip()]:
        parts = [p.strip() for p in line.split("|")] + ["", "", ""]
        out.append({"name": parts[0], "phone": parts[1], "url": parts[2], "note": parts[3]})
    return out


@bp.route("/playbooks/new", methods=["GET", "POST"])
@bp.route("/playbooks/<int:pb_id>/edit", methods=["GET", "POST"])
@admin_required
def playbook_form(pb_id=None):
    pb = db.get_or_404(Playbook, pb_id) if pb_id else None
    if request.method == "POST":
        f = request.form
        st = f.get("situation_type")
        dup = Playbook.query.filter_by(situation_type=st).first()
        if not st or not f.get("title") or (dup and (not pb or dup.id != pb.id)):
            flash("상황 유형·제목이 비었거나 같은 상황 유형의 플레이북이 이미 있습니다.", "danger")
            return redirect(request.url)
        p = pb or Playbook()
        p.situation_type = st
        p.title = f["title"].strip()
        p.summary = f.get("summary", "").strip()
        p.steps = _parse_steps(f.get("steps", ""))
        p.required_docs = [d.strip() for d in f.get("required_docs", "").split(",") if d.strip()]
        p.contacts = _parse_contacts(f.get("contacts", ""))
        p.laws = [db.session.get(Law, int(i)) for i in f.getlist("law_ids") if i]
        if f.get("reviewed") == "1":
            p.needs_review = False
        if not pb:
            db.session.add(p)
        db.session.commit()
        flash("플레이북을 저장했습니다.", "success")
        return redirect(url_for("laws.playbooks"))
    contacts_text = "\n".join(f"{c.get('name')} | {c.get('phone')} | {c.get('url')} | {c.get('note')}" for c in (pb.contacts if pb else []))
    return render_template("laws/playbook_form.html", pb=pb, steps_text=_steps_text(pb.steps if pb else []),
                           contacts_text=contacts_text, laws=Law.query.order_by(Law.name, Law.article).all())


@bp.route("/playbooks/<int:pb_id>/reviewed", methods=["POST"])
@admin_required
def playbook_reviewed(pb_id):
    pb = db.get_or_404(Playbook, pb_id)
    pb.needs_review = False
    log_activity("review_done", f"플레이북 검토 완료: {pb.title}")
    db.session.commit()
    flash("검토 완료로 표시했습니다.", "success")
    return redirect(request.referrer or url_for("laws.playbooks"))


# ================================================================ 상황 대응
@bp.route("/situations")
@admin_required
def situations():
    status = request.args.get("status")
    q = Situation.query
    if status:
        q = q.filter_by(status=status)
    return render_template("laws/situations.html", items=q.order_by(Situation.created_at.desc()).all(), status=status)


@bp.route("/situations/new", methods=["GET", "POST"])
@admin_required
def situation_new():
    if request.method == "POST":
        f = request.form
        emp = db.session.get(Employee, f.get("employee_id", type=int) or 0)
        st = f.get("situation_type")
        if not emp or st not in SITUATION_TYPES:
            flash("직원과 상황 유형을 선택해 주세요.", "danger")
            return redirect(url_for("laws.situation_new"))
        try:
            occurred = parse_date(f.get("occurred_on")) or date.today()
        except ValueError:
            occurred = date.today()
        sit = Situation(employee=emp, situation_type=st, description=f.get("description", "").strip(),
                        occurred_on=occurred, playbook=Playbook.query.filter_by(situation_type=st).first(),
                        created_by=current_user.id)
        db.session.add(sit)
        db.session.flush()
        advisor = get_advisor()
        if advisor.enabled and sit.description:
            sit.ai_summary = advisor.summarize(sit.description)
        log_activity("situation", f"상황 발생 등록: {SITUATION_TYPES[st]} - {emp.name_ko}", employee_id=emp.id,
                     entity_type="situation", entity_id=sit.id)
        db.session.commit()
        return redirect(url_for("laws.situation_detail", sit_id=sit.id))
    emps = Employee.query.filter_by(is_active=True).order_by(Employee.name_ko).all()
    return render_template("laws/situation_new.html", employees=emps, preset=request.args)


@bp.route("/situations/<int:sit_id>")
@admin_required
def situation_detail(sit_id):
    sit = db.get_or_404(Situation, sit_id)
    emp = sit.employee
    pb = sit.playbook
    laws = laws_for_situation(sit.situation_type, emp.visa_type)
    cases = search_cases(q=sit.description, situation_type=sit.situation_type, visa=emp.visa_type,
                         nationality=emp.nationality, strict_filter=False, limit=5)
    advisor = get_advisor()
    ai_text = None
    if advisor.enabled and request.args.get("ai") == "1":
        ai_text = advisor.recommend_path(sit, pb, [c for c, _, _ in cases], laws)
    base = sit.occurred_on or date.today()
    from datetime import timedelta

    timeline = []
    if pb:
        for s in sorted(pb.steps or [], key=lambda x: x.get("order", 0)):
            start = base + timedelta(days=int(s.get("offset_days", 0)))
            timeline.append({**s, "start": start, "end": start + timedelta(days=int(s.get("duration_days", 1)) - 1)})
    items = sit.checklist_items
    done = sum(1 for i in items if i.status == "done")
    return render_template("laws/situation_detail.html", sit=sit, emp=emp, pb=pb, laws=laws, cases=cases,
                           timeline=timeline, ai_enabled=advisor.enabled, ai_text=ai_text, items=items, done=done)


@bp.route("/situations/<int:sit_id>/apply", methods=["POST"])
@admin_required
def situation_apply(sit_id):
    sit = db.get_or_404(Situation, sit_id)
    if sit.checklist_items:
        flash("이미 이 경로로 진행 중입니다.", "info")
    elif not sit.playbook:
        flash("이 상황 유형에 등록된 플레이북이 없습니다. 플레이북을 먼저 등록해 주세요.", "warning")
    else:
        created = apply_playbook(sit)
        log_activity("situation_apply", f"처리 경로 적용: {sit.playbook.title} → 체크리스트·업무 {len(created)}건 생성",
                     employee_id=sit.employee_id, entity_type="situation", entity_id=sit.id)
        db.session.commit()
        flash(f"처리 경로를 적용했습니다. 체크리스트와 간트 업무 {len(created)}건을 등록했습니다.", "success")
    return redirect(url_for("laws.situation_detail", sit_id=sit.id))


@bp.route("/situations/<int:sit_id>/close", methods=["POST"])
@admin_required
def situation_close(sit_id):
    sit = db.get_or_404(Situation, sit_id)
    sit.status = "closed"
    log_activity("situation_close", f"상황 종료: {SITUATION_TYPES.get(sit.situation_type)} - {sit.employee.name_ko}",
                 employee_id=sit.employee_id, entity_type="situation", entity_id=sit.id)
    db.session.commit()
    flash("상황을 종료했습니다. 이번 대응을 사례로 남겨 두면 다음에 참고할 수 있습니다.", "info")
    return redirect(url_for("cases.form", situation=sit.id))
