"""Sozlamalar: hammasi muhit o'zgaruvchilaridan (agent/.env) o'qiladi."""
import os
from dataclasses import dataclass
from pathlib import Path


def _int_or_none(v: str | None) -> int | None:
    v = (v or "").strip()
    return int(v) if v else None


@dataclass(frozen=True)
class Config:
    telegram_token: str
    twenty_url: str
    twenty_api_key: str
    model: str
    effort: str
    staff_chat_id: int | None
    comments_group_id: int | None
    bilim_dir: Path
    db_path: Path
    timezone: str
    business_name: str
    provider: str          # "gemini" yoki "claude"
    gemini_api_key: str
    gemini_model: str
    gemini_fallback_model: str
    instagram_token: str
    instagram_app_secret: str
    instagram_verify_token: str
    instagram_api_version: str
    instagram_user_id: str
    facebook_app_id: str
    facebook_app_secret: str
    facebook_verify_token: str
    threads_token: str
    threads_app_secret: str
    admin_ids: tuple[int, ...]   # boshlang'ich adminlar (Telegram user ID); keyin admin paneldan qo'shiladi
    shop_url: str          # ilova manzili; bo'sh bo'lsa Cloudflare tunnel manzili avtomatik olinadi
    tunnel_metrics_url: str

    @staticmethod
    def load() -> "Config":
        return Config(
            telegram_token=os.environ.get("TELEGRAM_BOT_TOKEN", "").strip(),
            twenty_url=os.environ.get("TWENTY_URL", "http://server:3000").rstrip("/"),
            twenty_api_key=os.environ.get("TWENTY_API_KEY", "").strip(),
            model=os.environ.get("CLAUDE_MODEL", "claude-opus-5-5").strip(),
            effort=os.environ.get("CLAUDE_EFFORT", "low").strip(),
            staff_chat_id=_int_or_none(os.environ.get("STAFF_CHAT_ID")),
            comments_group_id=_int_or_none(os.environ.get("COMMENTS_GROUP_ID")),
            bilim_dir=Path(os.environ.get("BILIM_DIR", "/app/bilim")),
            db_path=Path(os.environ.get("DB_PATH", "/data/agent.db")),
            timezone=os.environ.get("TZ", "Asia/Tashkent"),
            business_name=os.environ.get("BUSINESS_NAME", "ASMO"),
            provider=os.environ.get("AI_PROVIDER", "gemini").strip().lower(),
            gemini_api_key=os.environ.get("GEMINI_API_KEY", "").strip(),
            gemini_model=os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite").strip(),
            gemini_fallback_model=os.environ.get("GEMINI_FALLBACK_MODEL", "gemini-3.1-flash-lite").strip(),
            instagram_token=os.environ.get("INSTAGRAM_ACCESS_TOKEN", "").strip(),
            instagram_app_secret=os.environ.get("INSTAGRAM_APP_SECRET", "").strip(),
            instagram_verify_token=os.environ.get("INSTAGRAM_VERIFY_TOKEN", "").strip(),
            instagram_api_version=os.environ.get("INSTAGRAM_API_VERSION", "v27.0").strip(),
            instagram_user_id=os.environ.get("INSTAGRAM_USER_ID", "").strip(),
            facebook_app_id=os.environ.get("FACEBOOK_APP_ID", "").strip(),
            facebook_app_secret=os.environ.get("FACEBOOK_APP_SECRET", "").strip(),
            facebook_verify_token=(os.environ.get("FACEBOOK_VERIFY_TOKEN")
                                   or os.environ.get("INSTAGRAM_VERIFY_TOKEN", "")).strip(),
            threads_token=os.environ.get("THREADS_ACCESS_TOKEN", "").strip(),
            threads_app_secret=os.environ.get("THREADS_APP_SECRET", "").strip(),
            admin_ids=tuple(int(x) for x in os.environ.get("ADMIN_IDS", "").replace(" ", "").split(",")
                            if x.lstrip("-").isdigit()),
            shop_url=os.environ.get("SHOP_URL", "").strip().rstrip("/"),
            tunnel_metrics_url=os.environ.get("TUNNEL_METRICS_URL", "http://tunnel:2000").strip().rstrip("/"),
        )
