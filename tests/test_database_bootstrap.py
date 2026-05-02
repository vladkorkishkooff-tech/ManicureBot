"""
Тесты bootstrap-логики базы данных.
"""
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import database
from database import Base, Master, MasterService, Service


def test_build_engine_kwargs_for_sqlite():
    kwargs = database._build_engine_kwargs("sqlite:///./test.db")

    assert kwargs == {"connect_args": {"check_same_thread": False}}


def test_build_engine_kwargs_for_postgres():
    kwargs = database._build_engine_kwargs("postgresql+psycopg://user:pass@localhost/db")

    assert kwargs["pool_pre_ping"] is True
    assert kwargs["pool_size"] > 0
    assert kwargs["max_overflow"] >= 0


def test_ensure_database_schema_raises_on_missing_tables(monkeypatch):
    monkeypatch.setattr(database, "get_missing_tables", lambda: {"appointments", "masters"})
    monkeypatch.setattr(database, "get_current_alembic_revision", lambda: None)
    monkeypatch.setattr(database, "get_expected_alembic_revision", lambda: "c6b834a20538")

    with pytest.raises(RuntimeError) as exc_info:
        database.ensure_database_schema(auto_migrate=False)

    message = str(exc_info.value)
    assert "appointments" in message
    assert "masters" in message
    assert "alembic upgrade head" in message


def test_ensure_database_schema_raises_on_revision_mismatch(monkeypatch):
    monkeypatch.setattr(database, "get_missing_tables", lambda: set())
    monkeypatch.setattr(database, "get_current_alembic_revision", lambda: "old-revision")
    monkeypatch.setattr(database, "get_expected_alembic_revision", lambda: "new-revision")

    with pytest.raises(RuntimeError) as exc_info:
        database.ensure_database_schema(auto_migrate=False)

    message = str(exc_info.value)
    assert "old-revision" in message
    assert "new-revision" in message


def test_seed_reference_data_is_idempotent(monkeypatch):
    test_engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    test_session_local = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)
    Base.metadata.create_all(bind=test_engine)

    monkeypatch.setattr(database, "SessionLocal", test_session_local)

    try:
        database.seed_reference_data()
        database.seed_reference_data()

        session = test_session_local()
        try:
            assert session.query(Master).count() == len(database.DEFAULT_MASTERS)
            assert session.query(Service).count() == len(database.DEFAULT_SERVICES)
            assert session.query(MasterService).count() == len(database.DEFAULT_MASTERS) * len(database.DEFAULT_SERVICES)
        finally:
            session.close()
    finally:
        Base.metadata.drop_all(bind=test_engine)


def test_seed_reference_data_fills_missing_master_service_pairs(monkeypatch):
    test_engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    test_session_local = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)
    Base.metadata.create_all(bind=test_engine)

    monkeypatch.setattr(database, "SessionLocal", test_session_local)

    try:
        session = test_session_local()
        try:
            master = Master(name="Тест мастер", specialty="Маникюр", is_available=True)
            service_one = Service(name="Маникюр", description="", base_price=1000, is_active=True)
            service_two = Service(name="Педикюр", description="", base_price=1500, is_active=True)
            session.add_all([master, service_one, service_two])
            session.commit()
            session.add(MasterService(
                master_id=master.id,
                service_id=service_one.id,
                custom_price=service_one.base_price,
                is_available=True,
            ))
            session.commit()
            master_id = master.id
            service_one_id = service_one.id
            service_two_id = service_two.id
        finally:
            session.close()

        database.seed_reference_data()

        session = test_session_local()
        try:
            pairs = {
                (relation.master_id, relation.service_id)
                for relation in session.query(MasterService).all()
            }
            assert (master_id, service_one_id) in pairs
            assert (master_id, service_two_id) in pairs
        finally:
            session.close()
    finally:
        Base.metadata.drop_all(bind=test_engine)
