"""
Модуль конфигурации.
Централизованно загружает и валидирует настройки из переменных окружения.
"""
from dataclasses import dataclass
from typing import Tuple
import os

from dotenv import load_dotenv


load_dotenv()


def _require_env(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise ValueError(f"{name} не указан в .env файле")
    return value


def _parse_bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _parse_int_tuple(value: str, name: str) -> Tuple[int, ...]:
    try:
        result = tuple(int(item.strip()) for item in value.split(",") if item.strip())
    except ValueError as e:
        raise ValueError(f"{name} должен содержать список целых чисел") from e

    if not result:
        raise ValueError(f"{name} не должен быть пустым")

    return result


@dataclass(frozen=True)
class Settings:
    """Набор настроек приложения."""

    telegram_bot_token: str
    admin_username: str
    admin_password: str
    database_url: str
    app_timezone: str
    secret_key: str
    telegram_proxy_url: str | None
    reminder_hours_before: Tuple[int, ...]
    work_start_hour: int
    work_end_hour: int
    slot_duration_minutes: int
    telegram_request_timeout_seconds: int
    telegram_connect_timeout_seconds: int
    admin_session_https_only: bool
    admin_session_max_age_seconds: int
    run_db_migrations_on_start: bool
    db_pool_size: int
    db_max_overflow: int
    db_pool_timeout_seconds: int
    db_pool_recycle_seconds: int


def load_settings() -> Settings:
    """Загрузка и валидация настроек приложения."""

    settings = Settings(
        telegram_bot_token=_require_env("TELEGRAM_BOT_TOKEN"),
        admin_username=os.getenv("ADMIN_USERNAME", "admin"),
        admin_password=_require_env("ADMIN_PASSWORD"),
        database_url=os.getenv("DATABASE_URL", "sqlite:///./manicure_salon.db"),
        app_timezone=os.getenv("APP_TIMEZONE", "Europe/Moscow"),
        secret_key=_require_env("SECRET_KEY"),
        telegram_proxy_url=os.getenv("TELEGRAM_PROXY_URL"),
        reminder_hours_before=_parse_int_tuple(
            os.getenv("REMINDER_HOURS_BEFORE", "24,2"),
            "REMINDER_HOURS_BEFORE",
        ),
        work_start_hour=int(os.getenv("WORK_START_HOUR", "9")),
        work_end_hour=int(os.getenv("WORK_END_HOUR", "20")),
        slot_duration_minutes=int(os.getenv("SLOT_DURATION_MINUTES", "30")),
        telegram_request_timeout_seconds=int(
            os.getenv("TELEGRAM_REQUEST_TIMEOUT_SECONDS", "60")
        ),
        telegram_connect_timeout_seconds=int(
            os.getenv("TELEGRAM_CONNECT_TIMEOUT_SECONDS", "30")
        ),
        admin_session_https_only=_parse_bool(
            os.getenv("ADMIN_SESSION_HTTPS_ONLY"),
            default=False,
        ),
        admin_session_max_age_seconds=int(
            os.getenv("ADMIN_SESSION_MAX_AGE_SECONDS", "1800")
        ),
        run_db_migrations_on_start=_parse_bool(
            os.getenv("RUN_DB_MIGRATIONS_ON_START"),
            default=False,
        ),
        db_pool_size=int(os.getenv("DB_POOL_SIZE", "5")),
        db_max_overflow=int(os.getenv("DB_MAX_OVERFLOW", "10")),
        db_pool_timeout_seconds=int(os.getenv("DB_POOL_TIMEOUT_SECONDS", "30")),
        db_pool_recycle_seconds=int(os.getenv("DB_POOL_RECYCLE_SECONDS", "1800")),
    )

    if settings.work_start_hour >= settings.work_end_hour:
        raise ValueError("WORK_START_HOUR должен быть меньше WORK_END_HOUR")

    if settings.slot_duration_minutes <= 0:
        raise ValueError("SLOT_DURATION_MINUTES должен быть положительным числом")

    if settings.telegram_request_timeout_seconds <= 0:
        raise ValueError("TELEGRAM_REQUEST_TIMEOUT_SECONDS должен быть положительным числом")

    if settings.telegram_connect_timeout_seconds <= 0:
        raise ValueError("TELEGRAM_CONNECT_TIMEOUT_SECONDS должен быть положительным числом")

    if settings.db_pool_size <= 0:
        raise ValueError("DB_POOL_SIZE должен быть положительным числом")

    if settings.db_max_overflow < 0:
        raise ValueError("DB_MAX_OVERFLOW не может быть отрицательным")

    if settings.db_pool_timeout_seconds <= 0:
        raise ValueError("DB_POOL_TIMEOUT_SECONDS должен быть положительным числом")

    if settings.db_pool_recycle_seconds <= 0:
        raise ValueError("DB_POOL_RECYCLE_SECONDS должен быть положительным числом")

    return settings


settings = load_settings()

# Обратная совместимость со старыми импортами.
TELEGRAM_BOT_TOKEN = settings.telegram_bot_token
ADMIN_USERNAME = settings.admin_username
ADMIN_PASSWORD = settings.admin_password
DATABASE_URL = settings.database_url
APP_TIMEZONE = settings.app_timezone
SECRET_KEY = settings.secret_key
TELEGRAM_PROXY_URL = settings.telegram_proxy_url
REMINDER_HOURS_BEFORE = list(settings.reminder_hours_before)
WORK_START_HOUR = settings.work_start_hour
WORK_END_HOUR = settings.work_end_hour
SLOT_DURATION_MINUTES = settings.slot_duration_minutes
TELEGRAM_REQUEST_TIMEOUT_SECONDS = settings.telegram_request_timeout_seconds
TELEGRAM_CONNECT_TIMEOUT_SECONDS = settings.telegram_connect_timeout_seconds
ADMIN_SESSION_HTTPS_ONLY = settings.admin_session_https_only
ADMIN_SESSION_MAX_AGE_SECONDS = settings.admin_session_max_age_seconds
RUN_DB_MIGRATIONS_ON_START = settings.run_db_migrations_on_start
DB_POOL_SIZE = settings.db_pool_size
DB_MAX_OVERFLOW = settings.db_max_overflow
DB_POOL_TIMEOUT_SECONDS = settings.db_pool_timeout_seconds
DB_POOL_RECYCLE_SECONDS = settings.db_pool_recycle_seconds
