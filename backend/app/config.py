"""실행 환경 설정. 비밀 값은 코드나 저장소가 아니라 환경변수(.env 포함)에서만 읽습니다."""
import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FRONTEND_DIST = ROOT / "frontend" / "dist"


def load_env_file(path=None):
    """프로젝트 루트의 .env 파일을 환경변수로 읽음 (이미 있는 값은 덮어쓰지 않음)."""
    path = Path(path or ROOT / ".env")
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


@dataclass(frozen=True)
class Settings:
    openai_api_key: str | None
    openai_model: str | None
    slack_webhook_url: str | None
    smtp_host: str | None
    smtp_port: int
    smtp_user: str | None
    smtp_password: str | None
    alert_email_to: str | None
    app_url: str
    cors_origins: tuple
    notify_interval: int
    ingest_token: str | None

    @property
    def email_config(self):
        """이메일 알림에 필요한 값이 모두 있을 때만 설정을 돌려줌."""
        if self.smtp_host and self.smtp_user and self.smtp_password and self.alert_email_to:
            return {"host": self.smtp_host, "port": self.smtp_port, "user": self.smtp_user,
                    "password": self.smtp_password, "to": self.alert_email_to}
        return None


@lru_cache
def get_settings():
    load_env_file()
    env = os.environ.get
    origins = tuple(o.strip() for o in env("CORS_ORIGINS", "").split(",") if o.strip())
    return Settings(
        openai_api_key=env("OPENAI_API_KEY") or None, openai_model=env("OPENAI_MODEL") or None,
        slack_webhook_url=env("SLACK_WEBHOOK_URL") or None,
        smtp_host=env("SMTP_HOST") or None, smtp_port=int(env("SMTP_PORT", "465")),
        smtp_user=env("SMTP_USER") or None, smtp_password=env("SMTP_PASSWORD") or None,
        alert_email_to=env("ALERT_EMAIL_TO") or None,
        app_url=env("APP_URL", ""), cors_origins=origins, notify_interval=int(env("NOTIFY_INTERVAL", "15")),
        ingest_token=env("INGEST_TOKEN") or None)
