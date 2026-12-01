import os
from dataclasses import dataclass

@dataclass(frozen=True)
class Settings:
    bot_token: str = os.getenv("BOT_TOKEN", "").strip()
    owner_id: int = int(os.getenv("OWNER_ID", "0") or 0)
    admin_ids_raw: str = os.getenv("ADMIN_IDS", "")
    api_id: int = int(os.getenv("API_ID") or os.getenv("TG_API_ID") or "30707859")
    api_hash: str = os.getenv("API_HASH") or os.getenv("TG_API_HASH") or "08f554c45ede1075a7c1d647d6405e11"
    encryption_key: str = os.getenv("SESSION_ENCRYPTION_KEY", "").strip()
    sqlite_path: str = os.getenv("SQLITE_PATH") or os.getenv("DB_PATH") or "data/koap.sqlite3"
    json_db_path: str = os.getenv("JSON_DB_PATH", "data/premium_db.json")
    backup_db_path: str = os.getenv("BACKUP_DB_PATH", "data/premium_db_backup.json")
    log_file_path: str = os.getenv("LOG_FILE_PATH", "data/xw_tool_v5.log")
    max_accounts: int = int(os.getenv("MAX_ACCOUNTS", "50"))
    silence_file: str = os.getenv("SILENCE_FILE", "assets/silence.ogg")
    check_concurrency: int = int(os.getenv("CHECK_CONCURRENCY", "10"))
    max_report_workers: int = int(os.getenv("MAX_REPORT_WORKERS", "50"))
    mail_interval_seconds: int = int(os.getenv("MAIL_INTERVAL_SECONDS", "60"))
    default_min_delay: float = float(os.getenv("DEFAULT_MIN_DELAY", "4.5"))
    default_max_delay: float = float(os.getenv("DEFAULT_MAX_DELAY", "8.0"))
    yandex_mail: str = os.getenv("YANDEX_MAIL", "").strip()
    yandex_app_password: str = os.getenv("YANDEX_APP_PASSWORD", "").strip()
    yandex_to_email: str = os.getenv("YANDEX_TO_EMAIL", "abuse@telegram.org").strip()
    log_level: str = os.getenv("LOG_LEVEL", "INFO")

    @property
    def allowed_admin_ids(self) -> set[int]:
        ids = {int(x.strip()) for x in self.admin_ids_raw.split(",") if x.strip().isdigit()}
        if self.owner_id:
            ids.add(self.owner_id)
        return ids

settings = Settings()
