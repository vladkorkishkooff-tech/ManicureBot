"""
Модуль работы с базой данных.
Содержит SQLAlchemy-модели, подключение к БД и bootstrap-логику.
"""
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Generator
import logging

from alembic import command
from alembic.config import Config as AlembicConfig
from alembic.script import ScriptDirectory
from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    create_engine,
    inspect,
    text,
)
from sqlalchemy.orm import Session, declarative_base, relationship, sessionmaker
from zoneinfo import ZoneInfo

from config import (
    APP_TIMEZONE,
    DATABASE_URL,
    DB_MAX_OVERFLOW,
    DB_POOL_RECYCLE_SECONDS,
    DB_POOL_SIZE,
    DB_POOL_TIMEOUT_SECONDS,
)


logger = logging.getLogger(__name__)
tz = ZoneInfo(APP_TIMEZONE)
Base = declarative_base()

REQUIRED_TABLES = frozenset(
    {
        "masters",
        "clients",
        "services",
        "master_services",
        "appointments",
        "notification_logs",
        "reviews",
    }
)

DEFAULT_MASTERS = (
    ("Анна Петрова", "Мастер маникюра"),
    ("Мария Сидорова", "Мастер педикюра"),
    ("Елена Козлова", "Мастер по наращиванию"),
    ("Ольга Волкова", "Мастер SPA-процедур"),
)

DEFAULT_SERVICES = (
    ("Маникюр классический", "Классический маникюр с покрытием", 1500),
    ("Маникюр аппаратный", "Аппаратный маникюр с покрытием", 2000),
    ("Педикюр классический", "Классический педикюр с покрытием", 2500),
    ("Педикюр аппаратный", "Аппаратный педикюр с покрытием", 3000),
    ("Наращивание ногтей", "Наращивание ногтей гелем", 3500),
    ("Дизайн ногтей", "Дизайн ногтей (за один ноготь)", 100),
    ("SPA-процедуры для рук", "Уходовые SPA-процедуры для рук", 2000),
)


def is_sqlite_database_url(database_url: str) -> bool:
    """Проверка, что используется SQLite."""

    return database_url.startswith("sqlite")


def _build_engine_kwargs(database_url: str) -> dict:
    """Подготовка параметров SQLAlchemy engine для конкретного драйвера."""

    if is_sqlite_database_url(database_url):
        return {"connect_args": {"check_same_thread": False}}

    return {
        "pool_pre_ping": True,
        "pool_size": DB_POOL_SIZE,
        "max_overflow": DB_MAX_OVERFLOW,
        "pool_timeout": DB_POOL_TIMEOUT_SECONDS,
        "pool_recycle": DB_POOL_RECYCLE_SECONDS,
    }


engine = create_engine(DATABASE_URL, **_build_engine_kwargs(DATABASE_URL))
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class Master(Base):
    """Модель мастера."""

    __tablename__ = "masters"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(100), nullable=False)
    specialty = Column(String(100))
    is_available = Column(Boolean, default=True)
    created_at = Column(DateTime, default=lambda: datetime.now(tz))

    appointments = relationship("Appointment", back_populates="master", cascade="all, delete-orphan")
    services = relationship("MasterService", back_populates="master", cascade="all, delete-orphan")


class Client(Base):
    """Модель клиента."""

    __tablename__ = "clients"

    id = Column(Integer, primary_key=True, index=True)
    telegram_user_id = Column(Integer, unique=True, index=True, nullable=True)
    name = Column(String(100), nullable=False)
    phone = Column(String(20), index=True)
    created_at = Column(DateTime, default=lambda: datetime.now(tz))

    appointments = relationship("Appointment", back_populates="client", cascade="all, delete-orphan")


class Service(Base):
    """Модель услуги."""

    __tablename__ = "services"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(100), nullable=False)
    description = Column(String(500))
    base_price = Column(Numeric(10, 2), default=0)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=lambda: datetime.now(tz))

    master_services = relationship("MasterService", back_populates="service", cascade="all, delete-orphan")
    appointments = relationship("Appointment", back_populates="service")


class MasterService(Base):
    """Модель связи мастера и услуги."""

    __tablename__ = "master_services"

    id = Column(Integer, primary_key=True, index=True)
    master_id = Column(Integer, ForeignKey("masters.id"), nullable=False)
    service_id = Column(Integer, ForeignKey("services.id"), nullable=False)
    custom_price = Column(Numeric(10, 2))
    is_available = Column(Boolean, default=True)

    master = relationship("Master", back_populates="services")
    service = relationship("Service", back_populates="master_services")


class Appointment(Base):
    """Модель записи клиента."""

    __tablename__ = "appointments"

    id = Column(Integer, primary_key=True, index=True)
    client_id = Column(Integer, ForeignKey("clients.id"), nullable=True)
    client_name = Column(String(100), index=True)
    client_phone = Column(String(20))
    telegram_user_id = Column(Integer, index=True, nullable=True)
    appointment_date = Column(DateTime, nullable=False, index=True)
    duration = Column(Integer, default=60)
    master_id = Column(Integer, ForeignKey("masters.id"), nullable=False)
    service_id = Column(Integer, ForeignKey("services.id"), nullable=True)
    is_confirmed = Column(Boolean, default=False)
    is_cancelled = Column(Boolean, default=False)
    notes = Column(String(500))
    created_at = Column(DateTime, default=lambda: datetime.now(tz))

    master = relationship("Master", back_populates="appointments")
    client = relationship("Client", back_populates="appointments")
    service = relationship("Service", back_populates="appointments")
    notifications = relationship("NotificationLog", back_populates="appointment", cascade="all, delete-orphan")
    reviews = relationship("Review", back_populates="appointment", cascade="all, delete-orphan")

    __table_args__ = (
        Index(
            "ix_unique_active_master_appointment_date",
            "master_id",
            "appointment_date",
            unique=True,
            sqlite_where=(is_cancelled == False),
            postgresql_where=(is_cancelled == False),
        ),
    )


class NotificationLog(Base):
    """Модель логирования уведомлений."""

    __tablename__ = "notification_logs"

    id = Column(Integer, primary_key=True, index=True)
    appointment_id = Column(Integer, ForeignKey("appointments.id"), nullable=False)
    notification_type = Column(String(50), nullable=False)
    scheduled_for = Column(DateTime, nullable=False)
    sent_at = Column(DateTime)
    status = Column(String(20), default="pending")
    error_message = Column(String(500))
    created_at = Column(DateTime, default=lambda: datetime.now(tz))

    appointment = relationship("Appointment", back_populates="notifications")


class Review(Base):
    """Модель отзыва клиента."""

    __tablename__ = "reviews"

    id = Column(Integer, primary_key=True, index=True)
    appointment_id = Column(Integer, ForeignKey("appointments.id"), nullable=False)
    rating = Column(Integer, nullable=False)
    comment = Column(String(500), nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(tz))

    appointment = relationship("Appointment", back_populates="reviews")


@contextmanager
def get_db_session() -> Generator[Session, None, None]:
    """
    Context manager для сессии БД.
    Гарантирует commit при успехе и rollback при ошибке.
    """

    db = SessionLocal()
    try:
        yield db
        db.commit()
    except Exception as e:
        db.rollback()
        logger.error(f"Ошибка БД: {e}")
        raise
    finally:
        db.close()


def _get_alembic_config() -> AlembicConfig:
    """Подготовка конфигурации Alembic для программного запуска миграций."""

    alembic_ini_path = Path(__file__).resolve().with_name("alembic.ini")
    config = AlembicConfig(str(alembic_ini_path))
    config.set_main_option("sqlalchemy.url", DATABASE_URL)
    return config


def run_migrations() -> None:
    """Применение всех миграций Alembic до `head`."""

    logger.info("Применяем миграции базы данных до head...")
    command.upgrade(_get_alembic_config(), "head")
    logger.info("Миграции базы данных применены")


def get_missing_tables() -> set[str]:
    """Возвращает список обязательных таблиц, которых нет в схеме БД."""

    existing_tables = set(inspect(engine).get_table_names())
    return set(REQUIRED_TABLES - existing_tables)


def get_current_alembic_revision() -> str | None:
    """Возвращает текущую ревизию Alembic из БД."""

    if "alembic_version" not in inspect(engine).get_table_names():
        return None

    with engine.connect() as connection:
        return connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one_or_none()


def get_expected_alembic_revision() -> str:
    """Возвращает ожидаемую head-ревизию Alembic."""

    return ScriptDirectory.from_config(_get_alembic_config()).get_current_head()


def ensure_database_schema(auto_migrate: bool = False) -> None:
    """
    Проверка готовности схемы БД.

    Если `auto_migrate=True`, сначала применяет Alembic-миграции.
    """

    if auto_migrate:
        run_migrations()

    missing_tables = get_missing_tables()
    if missing_tables:
        missing_list = ", ".join(sorted(missing_tables))
        raise RuntimeError(
            "Схема БД не готова. Отсутствуют таблицы: "
            f"{missing_list}. Выполните `alembic upgrade head` "
            "или включите RUN_DB_MIGRATIONS_ON_START=true для автоматического применения миграций."
        )

    current_revision = get_current_alembic_revision()
    expected_revision = get_expected_alembic_revision()
    if current_revision != expected_revision:
        raise RuntimeError(
            "Схема БД не синхронизирована с Alembic. "
            f"Текущая ревизия: {current_revision or 'отсутствует'}, "
            f"ожидается: {expected_revision}. "
            "Выполните `alembic upgrade head` или `python run_migrations.py prepare`."
        )


def _seed_default_masters(db: Session) -> None:
    if db.query(Master).count() > 0:
        return

    masters = [Master(name=name, specialty=specialty) for name, specialty in DEFAULT_MASTERS]
    db.add_all(masters)
    db.flush()
    logger.info("Добавлены мастера по умолчанию")


def _seed_default_services(db: Session) -> None:
    if db.query(Service).count() > 0:
        return

    services = [
        Service(name=name, description=description, base_price=base_price)
        for name, description, base_price in DEFAULT_SERVICES
    ]
    db.add_all(services)
    db.flush()
    logger.info("Добавлены услуги по умолчанию")


def _seed_default_master_services(db: Session) -> None:
    masters = db.query(Master).all()
    services = db.query(Service).all()
    existing_pairs = {
        (relation.master_id, relation.service_id)
        for relation in db.query(MasterService).all()
    }
    relations = [
        MasterService(
            master_id=master.id,
            service_id=service.id,
            custom_price=service.base_price,
            is_available=True,
        )
        for master in masters
        for service in services
        if (master.id, service.id) not in existing_pairs
    ]
    if not relations:
        return

    db.add_all(relations)
    logger.info("Добавлены отсутствующие связи мастер-услуга: %s", len(relations))


def seed_reference_data() -> None:
    """Идемпотентное заполнение справочных данных после применения миграций."""

    logger.info("Проверяем справочные данные базы...")

    with get_db_session() as db:
        _seed_default_masters(db)
        _seed_default_services(db)
        _seed_default_master_services(db)

    logger.info("Справочные данные базы готовы")


def init_db(auto_migrate: bool = False) -> None:
    """
    Подготовка БД к работе приложения.

    1. Проверяет, что схема приведена миграциями к актуальному состоянию.
    2. При необходимости инициализирует справочные данные.
    """

    logger.info("Подготовка базы данных...")
    ensure_database_schema(auto_migrate=auto_migrate)
    seed_reference_data()
    logger.info("База данных готова к работе")
