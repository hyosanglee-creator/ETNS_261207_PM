"""유사 사례: 등록·수정, '사례로 저장', FTS5 검색 + 유사도 정렬, 상세(당시 처리 이력·관련 법령)."""
from datetime import date, timedelta

from flask import Blueprint, flash, jsonify, redirect, render_template, request, url_for

from ..extensions import db
from ..models import SITUATION_TYPES, VISA_TYPES, ActivityLog, Case, ChecklistItem, Employee, Law, Situation, Task
from ..services import case_keywords, group_by_half, group_by_keyword, notify, search_cases
from ..utils import admin_required, parse_date

bp = Blueprint("cases", __name__, url_prefix="/cases")


def _opts():
    return {
        "nationalities": sorted({r[0] for r in db.session.query(Case.nationality).distinct() if r[0]}
                                | {r[0] for r in db.session.query(Employee.nationality).distinct() if r[0]}),
        "visas": sorted({r[0] for r in db.session.query(Case.visa_type).distinct() if r[0]} | set(VISA_TYPES)),
        "laws": Law.query.order_by(Law.name, Law.article).all(),
    }


@bp.route("/")
@admin_required
def index():
    a = request.args
    view = a.get("view") if a.get("view") in ("period", "keyword") else "period"
    results = search_cases(q=a.get("q"), situation_type=a.get("situation_type"), visa=a.get("visa"),
                           nationality=a.get("nationality"), outcome=a.get("outcome"))
    searched = any(a.get(k) for k in ("q", "situation_type", "visa", "nationality", "outcome"))
    all_keywords = group_by_keyword([r[0] for r in results], case_keywords)
    kw = a.get("kw")
    if kw:
        results = [r for r in results if kw in case_keywords(r[0])]
    if not searched:  # 검색 조건이 없으면 최신순
        results.sort(key=lambda r: r[0].occurred_on or date.min, reverse=True)
    info = {r[0].id: r for r in results}
    cases = [r[0] for r in results]
    periods = group_by_half(cases, lambda c: c.occurred_on)
    keywords = group_by_keyword(cases, case_keywords)
    new_ids = _new_case_ids()
    recent_cut = date.today() - timedelta(days=183)
    stats = {"total": len(cases), "recent": sum(1 for c in cases if c.occurred_on and c.occurred_on >= recent_cut),
             "new": len(new_ids & set(info)), "success": sum(1 for c in cases if c.outcome == "success")}
    return render_template("cases/index.html", view=view, periods=periods, keywords=keywords, info=info,
                           all_keywords=all_keywords[:24], kw=kw, new_ids=new_ids, stats=stats, searched=searched,
                           opts=_opts(), args=a)


def _new_case_ids():
    """현재 사용자가 아직 확인하지 않은 사례 알림 대상 + 최근 14일 등록 사례"""
    from flask_login import current_user

    from ..models import Notification, NotificationRead

    read = db.session.query(NotificationRead.notification_id).filter(NotificationRead.user_id == current_user.id)
    ids = {n.ref_id for n in Notification.query.filter(Notification.ref_type == "case", ~Notification.id.in_(read))}
    ids |= {c.id for c in Case.query.filter(Case.created_at >= date.today() - timedelta(days=14))}
    return ids


@bp.route("/api/similar")
@admin_required
def api_similar():
    a = request.args
    rows = search_cases(q=a.get("q"), situation_type=a.get("type"), visa=a.get("visa"),
                        nationality=a.get("nationality"), strict_filter=False, limit=a.get("limit", 5, type=int))
    return jsonify([{"id": c.id, "title": c.title, "score": s, "matched": m, "result": c.result} for c, s, m in rows])


def _prefill():
    """체크리스트·업무·상황에서 '사례로 저장'을 누르면 내용을 미리 채운다."""
    a = request.args
    form = {"occurred_on": date.today().isoformat()}
    emp = None
    if a.get("item"):
        item = db.session.get(ChecklistItem, int(a["item"]))
        if item:
            emp = item.employee
            started = item.task.start_date if item.task else item.created_at.date()
            form.update(title=item.title, description=item.description or "", response=item.memo or "",
                        result="완료" if item.status == "done" else "", source_entity=f"checklist_item:{item.id}",
                        duration_days=max(1, ((item.completed_at or date.today()) - started).days),
                        law_ids=[item.law_id] if item.law_id else [],
                        occurred_on=started.isoformat())
    elif a.get("task"):
        task = db.session.get(Task, int(a["task"]))
        if task:
            emp = task.employee
            form.update(title=task.name, source_entity=f"task:{task.id}", occurred_on=task.start_date.isoformat(),
                        duration_days=(task.end_date - task.start_date).days + 1,
                        result=f"진행률 {task.progress}%")
    elif a.get("situation"):
        sit = db.session.get(Situation, int(a["situation"]))
        if sit:
            emp = sit.employee
            steps = "\n".join(f"- {i.title} ({'완료' if i.status == 'done' else i.status})" for i in sit.checklist_items)
            form.update(title=f"{SITUATION_TYPES.get(sit.situation_type, sit.situation_type)} - {emp.nationality} {emp.visa_type}",
                        situation_type=sit.situation_type, description=sit.description or "",
                        response=steps, source_entity=f"situation:{sit.id}",
                        occurred_on=(sit.occurred_on or date.today()).isoformat(),
                        duration_days=max(1, (date.today() - (sit.occurred_on or date.today())).days),
                        law_ids=[l.id for l in sit.playbook.laws] if sit.playbook else [])
    if emp:
        form.update(nationality=emp.nationality, visa_type=emp.visa_type, employee_id=emp.id)
    return form


@bp.route("/new", methods=["GET", "POST"])
@bp.route("/<int:case_id>/edit", methods=["GET", "POST"])
@admin_required
def form(case_id=None):
    case = db.get_or_404(Case, case_id) if case_id else None
    if request.method == "POST":
        f = request.form
        if not f.get("title") or not f.get("situation_type"):
            flash("제목과 상황 유형은 필수입니다.", "danger")
            return render_template("cases/form.html", case=case, form=f, opts=_opts())
        c = case or Case()
        c.title = f["title"].strip()
        c.situation_type = f["situation_type"]
        c.nationality = f.get("nationality") or None
        c.visa_type = f.get("visa_type") or None
        try:
            c.occurred_on = parse_date(f.get("occurred_on"))
        except ValueError:
            c.occurred_on = date.today()
        c.description = f.get("description", "").strip()
        c.response = f.get("response", "").strip()
        c.result = f.get("result", "").strip()
        c.outcome = f.get("outcome", "success")
        c.duration_days = f.get("duration_days", type=int)
        c.tags = [t.strip().lstrip("#") for t in f.get("tags", "").replace("#", ",").split(",") if t.strip()]
        c.employee_id = f.get("employee_id", type=int) or c.employee_id
        c.source_entity = f.get("source_entity") or c.source_entity
        c.laws = [db.session.get(Law, int(i)) for i in f.getlist("law_ids") if i]
        if not case:
            db.session.add(c)
        db.session.flush()
        notify("case_updated" if case else "case_new", f"{'사례 수정' if case else '새 사례'}: {c.title}",
               body=c.result or c.description, link=url_for("cases.detail", case_id=c.id), ref_type="case", ref_id=c.id)
        db.session.commit()
        flash("사례를 저장했습니다.", "success")
        return redirect(url_for("cases.detail", case_id=c.id))
    if case:
        form_data = {
            "title": case.title, "situation_type": case.situation_type, "nationality": case.nationality,
            "visa_type": case.visa_type, "occurred_on": case.occurred_on.isoformat() if case.occurred_on else "",
            "description": case.description, "response": case.response, "result": case.result,
            "outcome": case.outcome, "duration_days": case.duration_days, "tags": ", ".join(case.tags or []),
            "law_ids": [l.id for l in case.laws], "employee_id": case.employee_id,
        }
    else:
        form_data = _prefill()
    return render_template("cases/form.html", case=case, form=form_data, opts=_opts())


@bp.route("/<int:case_id>")
@admin_required
def detail(case_id):
    case = db.get_or_404(Case, case_id)
    history = []
    if case.employee_id and case.occurred_on:
        start = case.occurred_on - timedelta(days=7)
        end = case.occurred_on + timedelta(days=(case.duration_days or 30) + 7)
        history = (ActivityLog.query.filter(ActivityLog.employee_id == case.employee_id,
                                            ActivityLog.created_at >= start, ActivityLog.created_at <= end + timedelta(days=1))
                   .order_by(ActivityLog.created_at).all())
    similar = search_cases(situation_type=case.situation_type, visa=case.visa_type, nationality=case.nationality,
                           q=" ".join(case.tags or []), strict_filter=False, limit=3, exclude_id=case.id)
    return render_template("cases/detail.html", case=case, history=history, similar=similar)


@bp.route("/<int:case_id>/delete", methods=["POST"])
@admin_required
def delete(case_id):
    case = db.get_or_404(Case, case_id)
    db.session.delete(case)
    db.session.commit()
    flash("사례를 삭제했습니다.", "warning")
    return redirect(url_for("cases.index"))
