"""공통 유틸: 권한 데코레이터, 변경 출처 컨텍스트, 날짜·상태 헬퍼."""
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import date, datetime
from functools import wraps

from flask import abort, redirect, request, session, url_for
from flask_login import current_user

# ---------------------------------------------------------------- 변경 출처
_change_ctx: ContextVar = ContextVar("change_ctx", default=None)


@contextmanager
def change_context(source="system", actor_name=None, user_id=None):
    """요청 밖(스케줄러·ESRM 수신)에서 이력의 출처/작업자를 지정한다."""
    token = _change_ctx.set({"source": source, "actor_name": actor_name or source, "user_id": user_id})
    try:
        yield
    finally:
        _change_ctx.reset(token)


def current_change_info():
    ctx = _change_ctx.get()
    if ctx:
        return ctx
    try:
        from flask import has_request_context

        if has_request_context() and current_user and current_user.is_authenticated:
            return {"source": "manual", "actor_name": current_user.display_name, "user_id": current_user.id}
    except Exception:  # noqa: BLE001
        pass
    return {"source": "system", "actor_name": "system", "user_id": None}


# ---------------------------------------------------------------- 권한
def _login_redirect(role):
    endpoint = "auth.admin_login" if role == "admin" else "auth.employee_login"
    return redirect(url_for(endpoint, next=request.full_path))


def admin_required(f):
    @wraps(f)
    def wrapper(*a, **kw):
        if not current_user.is_authenticated:
            return _login_redirect("admin")
        if current_user.role != "admin":
            abort(403)
        return f(*a, **kw)

    return wrapper


def employee_required(f):
    @wraps(f)
    def wrapper(*a, **kw):
        if not current_user.is_authenticated:
            return _login_redirect("employee")
        if current_user.role != "employee" or not current_user.employee_id:
            abort(403)
        return f(*a, **kw)

    return wrapper


def login_required_any(f):
    @wraps(f)
    def wrapper(*a, **kw):
        if not current_user.is_authenticated:
            return redirect(url_for("auth.index"))
        return f(*a, **kw)

    return wrapper


def check_employee_access(employee_id):
    """관리자는 전체, 직원은 본인만 접근 가능. 아니면 403."""
    if current_user.role == "admin":
        return
    if current_user.employee_id != int(employee_id):
        abort(403)


# ---------------------------------------------------------------- 날짜
def parse_date(value):
    if not value:
        return None
    if isinstance(value, date):
        return value
    value = str(value).strip()
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%Y.%m.%d", "%Y%m%d"):
        try:
            return datetime.strptime(value, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"날짜 형식이 올바르지 않습니다: {value}")


def dday_label(d):
    if d is None:
        return "-"
    n = (d - date.today()).days
    if n == 0:
        return "D-Day"
    return f"D-{n}" if n > 0 else f"D+{-n}"


def visa_level(days):
    """비자 만료 D-day → 배지 단계"""
    if days is None:
        return "secondary"
    if days < 0:
        return "expired"
    if days <= 30:
        return "d30"
    if days <= 60:
        return "d60"
    if days <= 90:
        return "d90"
    return "ok"


def get_lang():
    if current_user and getattr(current_user, "is_authenticated", False) and current_user.language:
        return session.get("lang", current_user.language)
    return session.get("lang", "ko")


def allowed_file(filename, allowed):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in allowed
