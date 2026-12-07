"""로그인·로그아웃 (관리자/직원 분리), 비밀번호 변경, 언어 전환."""
import re
from datetime import datetime

from flask import Blueprint, flash, redirect, render_template, request, session, url_for
from flask_login import current_user, login_required, login_user, logout_user

from ..extensions import db
from ..i18n import translate
from ..listeners import log_activity
from ..models import User
from ..utils import get_lang

bp = Blueprint("auth", __name__)


def _home_for(user):
    return url_for("admin.dashboard") if user.role == "admin" else url_for("employee.dashboard")


def _safe_next(default):
    nxt = request.args.get("next") or request.form.get("next")
    if nxt and nxt.startswith("/") and not nxt.startswith("//"):
        return nxt
    return default


@bp.route("/")
def index():
    if current_user.is_authenticated:
        return redirect(_home_for(current_user))
    return render_template("auth/choose.html")


def _do_login(role):
    if current_user.is_authenticated:
        if current_user.role == role:
            return redirect(_home_for(current_user))
        logout_user()
    lang = session.get("lang", "ko")
    if request.method == "POST":
        login_id = request.form.get("login_id", "").strip().lower()
        pw = request.form.get("password", "")
        user = User.query.filter(db.func.lower(User.login_id) == login_id).first()
        if not user or not user.check_password(pw) or not user.is_active:
            log_activity("login_failed", f"로그인 실패: {login_id} ({role})", source="system")
            db.session.commit()
            flash(translate("아이디 또는 비밀번호가 올바르지 않습니다.", lang), "danger")
        elif user.role != role:
            msg = "직원 계정은 직원 로그인 화면을 이용하세요." if user.role == "employee" else "관리자 계정은 관리자 로그인 화면을 이용하세요."
            flash(translate(msg, lang), "warning")
        else:
            login_user(user)
            session["direction"] = (user.employee.direction if user.employee else session.get("direction")) or "inbound"
            user.last_login_at = datetime.now()
            session["lang"] = user.language or "ko"
            log_activity("login", f"로그인: {user.display_name}", employee_id=user.employee_id)
            db.session.commit()
            return redirect(_safe_next(_home_for(user)))
    return render_template("auth/login.html", role=role)


@bp.route("/admin/login", methods=["GET", "POST"])
def admin_login():
    return _do_login("admin")


@bp.route("/employee/login", methods=["GET", "POST"])
def employee_login():
    return _do_login("employee")


@bp.route("/logout")
def logout():
    role = current_user.role if current_user.is_authenticated else "admin"
    logout_user()
    return redirect(url_for("auth.admin_login" if role == "admin" else "auth.employee_login"))


@bp.route("/password", methods=["GET", "POST"])
@login_required
def change_password():
    lang = get_lang()
    if request.method == "POST":
        cur, new, new2 = (request.form.get(k, "") for k in ("current", "new", "new2"))
        if not current_user.check_password(cur):
            flash(translate("현재 비밀번호가 올바르지 않습니다.", lang), "danger")
        elif new != new2 or len(new) < 4:
            flash(translate("새 비밀번호가 일치하지 않거나 4자 미만입니다.", lang), "danger")
        else:
            current_user.set_password(new)
            current_user.must_change_password = False
            log_activity("password_change", f"비밀번호 변경: {current_user.display_name}", employee_id=current_user.employee_id)
            db.session.commit()
            flash(translate("비밀번호가 변경되었습니다.", lang), "success")
            return redirect(_home_for(current_user))
    return render_template("auth/password.html")


@bp.route("/direction/<code>")
def set_direction(code):
    """관리자: Inbound(국내 외국인) / Outbound(해외 파견) 전환"""
    from ..direction import DIRECTIONS

    if code in DIRECTIONS and current_user.is_authenticated and current_user.role == "admin":
        session["direction"] = code
    ref = request.referrer or ""
    # 직원·고객사 상세처럼 특정 대상을 보던 화면이면 해당 목록으로, 아니면 보던 화면으로
    if re.search(r"/\d+(/|$|\?)", ref) or not ref:
        return redirect(url_for("admin.dashboard"))
    return redirect(ref)


@bp.route("/lang/<code>")
def set_lang(code):
    if code in ("ko", "en"):
        session["lang"] = code
        if current_user.is_authenticated:
            current_user.language = code
            db.session.commit()
    return redirect(request.referrer or url_for("auth.index"))
