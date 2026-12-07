"""애플리케이션 설정. 민감 정보는 .env 파일로 덮어쓴다."""
import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

# 서버 시간대: Vercel 은 UTC 로 돌기 때문에 한국 시간으로 맞춘다 (D-day·기한·이력 시각)
APP_TIMEZONE = os.getenv("APP_TIMEZONE", "Asia/Seoul")


def _apply_timezone(name):
    import time

    if not hasattr(time, "tzset"):  # Windows: 운영체제 시간대를 그대로 사용
        return
    if Path("/usr/share/zoneinfo", name).exists():
        os.environ["TZ"] = name
    elif name == "Asia/Seoul":
        os.environ["TZ"] = "KST-9"  # 시간대 파일이 없는 서버용 (한국은 서머타임 없음)
    else:
        return
    time.tzset()


_apply_timezone(APP_TIMEZONE)

# Vercel(서버리스)에서는 /tmp 만 쓸 수 있다 → DB·업로드를 /tmp 에 두고 시작할 때마다 샘플 데이터로 채운다
ON_VERCEL = bool(os.getenv("VERCEL"))
INSTANCE_DIR = Path("/tmp/instance") if ON_VERCEL else BASE_DIR / "instance"
UPLOAD_DIR = Path("/tmp/uploads") if ON_VERCEL else BASE_DIR / "uploads"


def _bool(name, default=False):
    return os.getenv(name, str(default)).lower() in ("1", "true", "yes", "on")


def _database_url():
    """DATABASE_URL 이 있으면 그 DB(예: Supabase Postgres), 없으면 instance/app.db (SQLite)"""
    url = os.getenv("DATABASE_URL", "").strip()
    if not url:
        return "sqlite:///" + (INSTANCE_DIR / "app.db").as_posix()
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):  # 드라이버를 psycopg2 로 고정 (SQLAlchemy 버전에 따라 기본값이 다름)
            url = "postgresql+psycopg2://" + url[len(prefix):]
    return url


class Config:
    SECRET_KEY = os.getenv("SECRET_KEY", "dev-secret-change-me")
    SQLALCHEMY_DATABASE_URI = _database_url()
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    UPLOAD_FOLDER = str(UPLOAD_DIR)
    # 업로드 파일을 Supabase Storage 에 저장 (세 값이 있으면 사용, 없으면 UPLOAD_FOLDER)
    SUPABASE_URL = os.getenv("SUPABASE_URL", "")
    SUPABASE_SERVICE_ROLE_KEY = os.getenv("SUPABASE_SERVICE_ROLE_KEY", "")
    SUPABASE_STORAGE_BUCKET = os.getenv("SUPABASE_STORAGE_BUCKET", "uploads")
    MAX_CONTENT_LENGTH = 10 * 1024 * 1024  # 10MB
    ALLOWED_EXTENSIONS = {"pdf", "jpg", "jpeg", "png"}
    WTF_CSRF_TIME_LIMIT = None

    # ESRM 연동: mock | real  (real 이고 URL/KEY 가 모두 있으면 실제 API 사용)
    ESRM_MODE = os.getenv("ESRM_MODE", "mock")
    ESRM_BASE_URL = os.getenv("ESRM_BASE_URL", "")
    ESRM_API_KEY = os.getenv("ESRM_API_KEY", "")
    ESRM_TIMEOUT = int(os.getenv("ESRM_TIMEOUT", "10"))
    ESRM_SYNC_INTERVAL_MIN = int(os.getenv("ESRM_SYNC_INTERVAL_MIN", "10"))
    ESRM_MOCK_FAIL_RATE = float(os.getenv("ESRM_MOCK_FAIL_RATE", "0.1"))
    ESRM_AUTO_PUSH = _bool("ESRM_AUTO_PUSH", True)

    # 국가법령정보센터 Open API (law.go.kr) 인증값 OC
    LAW_API_OC = os.getenv("LAW_API_OC", "")

    # (선택) AI 요약·추천
    AI_API_KEY = os.getenv("AI_API_KEY", "")
    AI_MODEL = os.getenv("AI_MODEL", "claude-opus-5-5")

    VISA_ALERT_DAYS = [30, 60, 90]
    DEFAULT_LANGUAGE = "ko"
    SCHEDULER_ENABLED = _bool("SCHEDULER_ENABLED", not ON_VERCEL)


class DevelopmentConfig(Config):
    DEBUG = True


class ProductionConfig(Config):
    DEBUG = False


class TestingConfig(Config):
    TESTING = True
    WTF_CSRF_ENABLED = False
    SCHEDULER_ENABLED = False
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
