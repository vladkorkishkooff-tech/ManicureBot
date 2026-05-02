"""
Фикстуры для тестов.
"""
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, Session
from sqlalchemy.pool import StaticPool
from zoneinfo import ZoneInfo
from datetime import datetime

from database import Base, Master, Service, MasterService, Client, Appointment
from config import APP_TIMEZONE


# Тестовая БД в памяти
TEST_DATABASE_URL = "sqlite:///:memory:"


@pytest.fixture(scope="session")
def engine():
    """Создание движка БД для тестов"""
    return create_engine(
        TEST_DATABASE_URL,
        connect_args={"check_same_thread": False},
        poolclass=StaticPool
    )


@pytest.fixture(scope="session")
def tables(engine):
    """Создание таблиц в тестовой БД"""
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)


@pytest.fixture(scope="function")
def db_session(engine, tables) -> Session:
    """
    Фикстура сессии БД.
    
    Каждый тест получает чистую сессию.
    После теста — rollback.
    """
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    session = SessionLocal()
    
    try:
        for table in reversed(Base.metadata.sorted_tables):
            session.execute(table.delete())
        session.commit()
        yield session
    finally:
        session.rollback()
        for table in reversed(Base.metadata.sorted_tables):
            session.execute(table.delete())
        session.commit()
        session.close()


@pytest.fixture(scope="function")
def masters(db_session: Session):
    """Фикстура с тестовыми мастерами"""
    masters = [
        Master(name="Анна Петрова", specialty="Мастер маникюра", is_available=True),
        Master(name="Мария Сидорова", specialty="Мастер педикюра", is_available=True),
        Master(name="Елена Козлова", specialty="Мастер по наращиванию", is_available=False),
    ]
    db_session.add_all(masters)
    db_session.commit()
    return masters


@pytest.fixture(scope="function")
def services(db_session: Session):
    """Фикстура с тестовыми услугами"""
    services = [
        Service(name="Маникюр классический", description="Классический маникюр", base_price=1500),
        Service(name="Педикюр классический", description="Классический педикюр", base_price=2500),
        Service(name="Наращивание ногтей", description="Наращивание гелем", base_price=3500),
    ]
    db_session.add_all(services)
    db_session.commit()
    return services


@pytest.fixture(scope="function")
def master_services(db_session: Session, masters, services):
    """Фикстура связи мастер-услуга"""
    relations = []
    for master in masters:
        for service in services:
            relations.append(MasterService(
                master_id=master.id,
                service_id=service.id,
                custom_price=service.base_price,
                is_available=True
            ))
    db_session.add_all(relations)
    db_session.commit()
    return relations


@pytest.fixture
def tz():
    """Часовой пояс для тестов"""
    return ZoneInfo(APP_TIMEZONE)


@pytest.fixture
def now(tz):
    """Текущее время для тестов"""
    return datetime.now(tz)
