"""Application Factory."""
import logging
import os
from datetime import date
from logging.handlers import RotatingFileHandler
from pathlib import Path

from flask import Flask, render_template, session
from flask_login import current_user
from sqlalchemy import event, text
from sqlalchemy.engine import Engine

from config import BASE_DIR, INSTANCE_DIR, DevelopmentConfig

from .extensions import csrf, db, login_manager


@event.listens_for(Engine, "connect")
def _sqlite_pragmas(dbapi_conn, _):
    import sqlite3

    if not isinstance(dbapi_conn, sqlite3.Connection):  # Postgres 등에서는 실행하지 않는다
        return
    try:
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()
    except Exception:  # noqa: BLE001
        pass


FTS_SQL = [
    """CREATE VIRTUAL TABLE IF NOT EXISTS cases_fts USING fts5(
        title, description, response, result, tags, content='cases', content_rowid='id', tokenize='unicode61')""",
    """CREATE TRIGGER IF NOT EXISTS cases_ai AFTER INSERT ON cases BEGIN
        INSERT INTO cases_fts(rowid, title, description, response, result, tags)
        VALUES (new.id, new.title, new.description, new.response, new.result, new.tags); END""",
    """CREATE TRIGGER IF NOT EXISTS cases_ad AFTER DELETE ON cases BEGIN
        INSERT INTO cases_fts(cases_fts, rowid, title, description, response, result, tags)
        VALUES ('delete', old.id, old.title, old.description, old.response, old.result, old.tags); END""",
    """CREATE TRIGGER IF NOT EXISTS cases_au AFTER UPDATE ON cases BEGIN
        INSERT INTO cases_fts(cases_fts, rowid, title, description, response, result, tags)
        VALUES ('delete', old.id, old.title, old.description, old.response, old.result, old.tags);
        INSERT INTO cases_fts(rowid, title, description, response, result, tags)
        VALUES (new.id, new.title, new.description, new.response, new.result, new.tags); END""",
]


def is_sqlite():
    return db.engine.dialect.name == "sqlite"


def setup_fts(app):
    if not is_sqlite():  # Postgres: 전문 검색은 LIKE 로 대체
        return
    try:
        for sql in FTS_SQL:
            db.session.execute(text(sql))
        db.session.commit()
    except Exception as e:  # noqa: BLE001  FTS5 미지원 환경 → LIKE 검색으로 대체
        db.session.rollback()
        app.logger.warning("FTS5 를 사용할 수 없어 LIKE 검색으로 대체합니다: %s", e)


def create_app(config_class=DevelopmentConfig):
    app = Flask(
        __name__,
        instance_path=str(INSTANCE_DIR),
        template_folder=str(BASE_DIR / "templates"),
        static_folder=str(BASE_DIR / "static"),
    )
    app.config.from_object(config_class)
    _static_versions = {}

    @app.url_defaults
    def _static_version(endpoint, values):
        """CSS·JS 링크에 파일 내용 해시를 붙여 배포 후 브라우저가 옛 파일을 쓰지 않게 한다 (?v=…)"""
        fn = values.get("filename") if endpoint == "static" else None
        if not fn or "v" in values or not fn.endswith((".css", ".js")):
            return
        if fn not in _static_versions:
            import hashlib

            try:
                with open(os.path.join(app.static_folder, fn), "rb") as f:
                    _static_versions[fn] = hashlib.md5(f.read()).hexdigest()[:8]
            except OSError:
                _static_versions[fn] = None
        if _static_versions[fn]:
            values["v"] = _static_versions[fn]
    if app.config["SQLALCHEMY_DATABASE_URI"].startswith("sqlite"):
        app.config.setdefault("SQLALCHEMY_ENGINE_OPTIONS", {"connect_args": {"timeout": 15, "check_same_thread": False}})
    else:
        # 서버리스(Vercel) + Supabase 풀러: 연결을 오래 붙잡지 않는다
        from sqlalchemy.pool import NullPool

        app.config.setdefault("SQLALCHEMY_ENGINE_OPTIONS", {
            "poolclass": NullPool, "pool_pre_ping": True,
            "connect_args": {"connect_timeout": 10, "application_name": "etns-web"},
        })
    Path(app.instance_path).mkdir(parents=True, exist_ok=True)
    Path(app.config["UPLOAD_FOLDER"]).mkdir(parents=True, exist_ok=True)

    _setup_logging(app)
    db.init_app(app)
    csrf.init_app(app)
    login_manager.init_app(app)
    login_manager.login_view = "auth.index"
    login_manager.login_message = "로그인이 필요합니다."
    login_manager.login_message_category = "warning"

    from .models import User

    @login_manager.user_loader
    def load_user(uid):
        return db.session.get(User, int(uid))

    from .listeners import register_listeners

    with app.app_context():
        register_listeners()
    from .direction import register_direction_filter

    register_direction_filter()

    _register_blueprints(app)
    _register_template_helpers(app)
    _register_errors(app)
    _register_health(app)
    _register_cli(app)

    with app.app_context():
        db.create_all()
        _ensure_columns()
        _lock_down_postgres(app)
        setup_fts(app)
        from .seed import backfill, seed_if_empty

        if not seed_if_empty():
            backfill()
        from .reloc.seed import rebalance_demo_dates, seed_reloc

        try:
            seed_reloc()
        except Exception as e:  # noqa: BLE001  샘플 데이터 실패가 앱 시작을 막지 않게
            db.session.rollback()
            app.logger.warning("릴로케이션 샘플 데이터를 넣지 못했습니다: %s", e)
        try:
            rebalance_demo_dates()
        except Exception as e:  # noqa: BLE001
            db.session.rollback()
            app.logger.warning("시연용 기한을 정리하지 못했습니다: %s", e)
        try:
            from .reloc.seed import seed_housing, seed_housing_v2, seed_housing_v3

            seed_housing()
            seed_housing_v2()
            seed_housing_v3()
        except Exception as e:  # noqa: BLE001
            db.session.rollback()
            app.logger.warning("집 요구사항 기본 목록을 넣지 못했습니다: %s", e)

    _start_scheduler(app)
    return app


def _setup_logging(app):
    log_dir = Path(app.instance_path) / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(log_dir / "app.log", maxBytes=1_000_000, backupCount=3, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    handler.setLevel(logging.INFO)
    app.logger.addHandler(handler)
    app.logger.setLevel(logging.INFO)


def _register_blueprints(app):
    from .admin.routes import bp as admin_bp
    from .auth.routes import bp as auth_bp
    from .cases.routes import bp as cases_bp
    from .clients.routes import bp as clients_bp
    from .employee.routes import bp as employee_bp
    from .laws.routes import bp as laws_bp
    from .lifecycle.routes import bp as lifecycle_bp
    from .reloc.routes import bp as reloc_bp

    for bp in (auth_bp, admin_bp, clients_bp, employee_bp, lifecycle_bp, cases_bp, laws_bp, reloc_bp):
        app.register_blueprint(bp)


def _register_template_helpers(app):
    from .i18n import translate
    from .models import (
        BASE_DATE_TYPES, CHAT_TYPES, NOTE_IMPORTANCE, NOTE_KIND_ICONS, NOTE_KINDS, PRIORITY_LABELS, SITUATION_TYPES, STATUS_LABELS, STATUS_LABELS_EN,
        VISA_LEAD_DAYS, RELOC_PHASES, NOTE_TYPES, NOTE_TYPE_ICONS, REQUESTERS, CHANNELS,
    )
    from .direction import DIRECTIONS, direction_info
    from .utils import dday_label, get_lang, visa_level

    @app.context_processor
    def inject():
        lang = get_lang() if current_user.is_authenticated else session.get("lang", "ko")
        return {
            "_": lambda s: translate(s, lang),
            "lang": lang,
            "today": date.today(),
            "SITUATION_TYPES": SITUATION_TYPES,
            "BASE_DATE_TYPES": BASE_DATE_TYPES,
            "status_label": lambda s: (STATUS_LABELS_EN if lang == "en" else STATUS_LABELS).get(
                s, translate("임박", lang) if s == "imminent" else s),
            "dday": dday_label,
            "visa_level": visa_level,
            "PRIORITY_LABELS": PRIORITY_LABELS,
            "VISA_LEAD_DAYS": VISA_LEAD_DAYS,
            "NOTE_KINDS": NOTE_KINDS,
            "DIR": direction_info(),
            "DIRECTIONS": DIRECTIONS,
            "CHAT_TYPES": CHAT_TYPES,
            "NOTE_KIND_ICONS": NOTE_KIND_ICONS,
            "NOTE_IMPORTANCE": NOTE_IMPORTANCE,
            "RELOC_PHASES": RELOC_PHASES,
            "NOTE_TYPES": NOTE_TYPES,
            "NOTE_TYPE_ICONS": NOTE_TYPE_ICONS,
            "REQUESTERS": REQUESTERS,
            "CHANNELS": CHANNELS,
            **_notification_context(),
        }

    @app.template_filter("d")
    def fmt_date(value):
        return value.strftime("%Y-%m-%d") if value else "-"

    @app.template_filter("won")
    def fmt_won(value):
        return f"{int(value):,}원" if value else "-"

    @app.template_filter("dt")
    def fmt_dt(value):
        return value.strftime("%Y-%m-%d %H:%M") if value else "-"


def _notification_context():
    """관리자 상단 종 아이콘·팝업용: 읽지 않은 알림"""
    if not current_user.is_authenticated or current_user.role != "admin":
        return {"nav_counts": {}}
    from .models import Notification, NotificationRead

    read_ids = db.session.query(NotificationRead.notification_id).filter(NotificationRead.user_id == current_user.id)
    unread = (Notification.query.filter(~Notification.id.in_(read_ids))
              .order_by(Notification.created_at.desc()).all())
    recent = Notification.query.order_by(Notification.created_at.desc()).limit(8).all()
    unread_ids = {n.id for n in unread}
    return {"notif_unread": unread, "notif_recent": recent, "notif_unread_ids": unread_ids, "nav_counts": _nav_counts()}


def _nav_counts():
    """사이드바 숫자 배지: 처리할 일이 있는 메뉴만 표시"""
    from .models import Inquiry, PackageSend

    try:
        pending_docs = sum(1 for p in PackageSend.query.filter_by(status="sent").all() if p.doc_counts.get("pending"))
        return {
            "inquiries": Inquiry.query.filter_by(status="open").count(),
            "packages": pending_docs,
            "clients": _client_alert_count(),
        }
    except Exception:  # noqa: BLE001
        return {}


def _client_alert_count():
    from .models import Client

    return sum(1 for c in Client.query.filter_by(is_active=True).all() if c.alert_level == "critical")


def _lock_down_postgres(app):
    """Supabase: 외부 데이터 API(anon·authenticated)로 표를 읽지 못하게 한다.
    RLS 를 켜고 정책은 두지 않는다 → 웹앱(테이블 소유자 postgres)만 접근 가능. 새로 생긴 표에도 적용."""
    if is_sqlite():
        return
    try:
        with db.engine.begin() as conn:
            open_tables = [r[0] for r in conn.execute(text(
                "select tablename from pg_tables where schemaname = 'public' and not rowsecurity"))]
            api_roles = [r[0] for r in conn.execute(text(
                "select rolname from pg_roles where rolname in ('anon', 'authenticated')"))]
            for t in open_tables:
                conn.execute(text(f'alter table public."{t}" enable row level security'))
                for role in api_roles:
                    conn.execute(text(f'revoke all on table public."{t}" from {role}'))
            if api_roles:
                roles = ", ".join(api_roles)
                conn.execute(text(f"alter default privileges in schema public revoke all on tables from {roles}"))
                conn.execute(text(f"alter default privileges in schema public revoke all on sequences from {roles}"))
        if open_tables:
            app.logger.info("RLS 적용: %s", ", ".join(open_tables))
    except Exception as e:  # noqa: BLE001
        app.logger.warning("Postgres 보안 설정을 적용하지 못했습니다: %s", e)


def _ensure_columns():
    """기존 DB 에 새 컬럼이 없으면 추가 (간단 마이그레이션)."""
    wanted = {"checklist_items": [("priority", "VARCHAR(10)")], "laws": [("keywords", "JSON")],
              "employees": [("client_id", "INTEGER REFERENCES clients(id)"), ("chat_type", "VARCHAR(20)"),
                            ("chat_id", "VARCHAR(200)"), ("direction", "VARCHAR(10) NOT NULL DEFAULT 'inbound'"),
                            ("country", "VARCHAR(50)")],
              "lifecycle_stages": [("direction", "VARCHAR(10) NOT NULL DEFAULT 'inbound'")],
              "client_notes": [("cost", "INTEGER"), ("cost_paid", "BOOLEAN NOT NULL DEFAULT {false}")],
              "notifications": [("dedupe_key", "VARCHAR(200)")],
              "clients": [("visa_notice_days", "INTEGER"), ("housing_limit", "INTEGER"), ("cost_policy", "TEXT")]}
    wanted["employees"] += [(c, "DATE") for c in ("ccvi_issue_date", "visa_issue_date", "planned_entry_date",
                                                   "passport_expiry", "move_date", "lease_end", "planned_departure_date")]
    wanted["employees"] += [("reloc_phase", "VARCHAR(10)"), ("contact_channel", "VARCHAR(10)")]
    from sqlalchemy import inspect as sa_inspect

    false = "0" if is_sqlite() else "false"
    with db.engine.begin() as conn:
        insp = sa_inspect(conn)
        for table, cols in wanted.items():
            if not insp.has_table(table):
                continue
            have = {c["name"] for c in insp.get_columns(table)}
            for name, typ in cols:
                if name not in have:
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {typ.format(false=false)}"))


def _register_health(app):
    @app.route("/healthz")
    def healthz():
        """상태 확인 (로그인 불필요, 민감 정보 없음): 서버 시각·DB 종류·파일 저장소"""
        from datetime import datetime

        from flask import jsonify

        from . import storage
        from .models import LifecycleStage

        try:
            ok = LifecycleStage.query.count() > 0
        except Exception:  # noqa: BLE001
            db.session.rollback()
            ok = False
        return jsonify({"time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "date": date.today().isoformat(),
                        "db": db.engine.dialect.name, "db_ok": ok,
                        "files": "supabase-storage" if storage.using_supabase() else "local"})


def _register_errors(app):
    for code in (403, 404, 500):
        def handler(e, code=code):
            if code == 500:
                db.session.rollback()
            return render_template("errors/error.html", code=code), code

        app.register_error_handler(code, handler)


def _register_cli(app):
    @app.cli.command("reset-db")
    def reset_db():
        """DB 를 지우고 샘플 데이터를 다시 넣는다: flask --app run reset-db"""
        from .seed import seed_if_empty

        with db.engine.begin() as conn:
            if is_sqlite():
                conn.execute(text("PRAGMA foreign_keys=OFF"))
                conn.execute(text("DROP TABLE IF EXISTS cases_fts"))
                for name in ("cases_ai", "cases_ad", "cases_au"):
                    conn.execute(text(f"DROP TRIGGER IF EXISTS {name}"))
            db.metadata.drop_all(bind=conn)
            if is_sqlite():
                conn.execute(text("PRAGMA foreign_keys=ON"))
        db.create_all()
        setup_fts(app)
        seed_if_empty()
        from .reloc.seed import rebalance_demo_dates, seed_reloc

        seed_reloc()
        rebalance_demo_dates()
        from .reloc.seed import seed_housing, seed_housing_v2, seed_housing_v3

        seed_housing()
        seed_housing_v2()
        seed_housing_v3()
        print("DB 초기화 및 샘플 데이터 입력 완료")


def _start_scheduler(app):
    if not app.config.get("SCHEDULER_ENABLED") or app.testing:
        return
    # 디버그 리로더의 부모 프로세스에서는 시작하지 않는다 (중복 실행 방지)
    if app.debug and os.environ.get("WERKZEUG_RUN_MAIN") != "true":
        return
    try:
        from apscheduler.schedulers.background import BackgroundScheduler
    except ImportError:
        app.logger.warning("APScheduler 미설치: 주기 동기화를 사용하지 않습니다.")
        return

    from .services import refresh_overdue

    def job_overdue():
        with app.app_context():
            try:
                refresh_overdue()
            finally:
                db.session.remove()

    scheduler = BackgroundScheduler(daemon=True)
    scheduler.add_job(job_overdue, "cron", hour=0, minute=5, id="overdue_refresh")
    scheduler.start()
    app.extensions["scheduler"] = scheduler
    app.logger.info("스케줄러 시작")
