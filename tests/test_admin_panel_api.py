"""
Интеграционные тесты admin API.
"""
from datetime import date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from admin_panel import app, get_db
from config import ADMIN_PASSWORD, ADMIN_USERNAME
from database import Appointment, Master, MasterService, Service
from runtime_context import set_notification_service
from services.appointment_service import AppointmentService


@pytest.fixture
def admin_client(db_session: Session):
    """Авторизованный клиент админ-панели с тестовой БД."""

    def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    set_notification_service(None)

    with TestClient(app) as client:
        response = client.post(
            "/login",
            data={"username": ADMIN_USERNAME, "password": ADMIN_PASSWORD},
            follow_redirects=False,
        )
        assert response.status_code == 303
        yield client

    app.dependency_overrides.clear()


class TestAdminPanelApi:
    """Интеграционные тесты admin API."""

    def test_calendar_filters_by_master(
        self, admin_client: TestClient, db_session: Session, masters, services, master_services, tz
    ):
        """Календарь должен фильтровать события по мастеру на сервере."""
        appointment_service = AppointmentService(db_session)
        appointment_service.create_appointment(
            telegram_user_id=111,
            client_name="Клиент 1",
            client_phone="+79990000001",
            master_id=masters[0].id,
            service_id=services[0].id,
            appointment_date=datetime(2026, 3, 20, 9, 0, tzinfo=tz),
            duration=60,
        )
        appointment_service.create_appointment(
            telegram_user_id=222,
            client_name="Клиент 2",
            client_phone="+79990000002",
            master_id=masters[1].id,
            service_id=services[0].id,
            appointment_date=datetime(2026, 3, 20, 11, 0, tzinfo=tz),
            duration=60,
        )

        response = admin_client.get(f"/api/appointments/calendar?master_id={masters[0].id}")

        assert response.status_code == 200
        events = response.json()
        assert len(events) == 1
        assert events[0]["extendedProps"]["master"] == masters[0].name

        appointment_service.close()

    def test_delete_appointment_soft_cancels(
        self, admin_client: TestClient, db_session: Session, masters, services, master_services, tz
    ):
        """Удаление записи через API должно выполнять soft cancel, а не hard delete."""
        appointment_service = AppointmentService(db_session)
        appointment = appointment_service.create_appointment(
            telegram_user_id=333,
            client_name="Клиент 3",
            client_phone="+79990000003",
            master_id=masters[0].id,
            service_id=services[0].id,
            appointment_date=datetime(2026, 3, 20, 13, 0, tzinfo=tz),
            duration=60,
        )

        response = admin_client.delete(f"/api/appointments/{appointment.id}")

        assert response.status_code == 200
        db_session.expire_all()
        db_appointment = db_session.query(Appointment).filter(Appointment.id == appointment.id).first()
        assert db_appointment is not None
        assert db_appointment.is_cancelled is True

        appointment_service.close()

    def test_create_appointment_api_uses_service_validation(
        self, admin_client: TestClient, db_session: Session, masters, services, master_services, tz
    ):
        """API создания записи должен использовать валидацию сервисного слоя."""
        relation = next(
            item for item in master_services
            if item.master_id == masters[0].id and item.service_id == services[0].id
        )
        relation.is_available = False
        db_session.commit()

        response = admin_client.post("/api/appointments", json={
            "telegram_user_id": 444,
            "client_name": "Клиент 4",
            "client_phone": "+79990000004",
            "master_id": masters[0].id,
            "service_id": services[0].id,
            "appointment_date": datetime(2026, 3, 20, 15, 0, tzinfo=tz).isoformat(),
            "duration": 60,
            "notes": "",
        })

        assert response.status_code == 400
        assert "не оказывает" in response.json()["detail"]

    def test_create_appointment_api_assigns_time_by_date(
        self, admin_client: TestClient, db_session: Session, masters, services, master_services, tz
    ):
        """API создания записи должен назначать первое свободное время по выбранной дате."""
        appointment_service = AppointmentService(db_session)
        appointment_service.create_appointment(
            telegram_user_id=555,
            client_name="Клиент 5",
            client_phone="+79990000005",
            master_id=masters[0].id,
            service_id=services[0].id,
            appointment_date=datetime(2026, 3, 20, 9, 0, tzinfo=tz),
            duration=60,
        )

        response = admin_client.post("/api/appointments", json={
            "telegram_user_id": 556,
            "client_name": "Клиент 6",
            "client_phone": "+79990000006",
            "master_id": masters[0].id,
            "service_id": services[0].id,
            "appointment_date": date(2026, 3, 20).isoformat(),
            "duration": 60,
            "notes": "",
        })

        assert response.status_code == 200
        assert response.json()["appointment_date"].startswith("2026-03-20T10:00:00")
        appointment_service.close()

    def test_update_appointment_api_reassigns_time_by_date(
        self, admin_client: TestClient, db_session: Session, masters, services, master_services, tz
    ):
        """API обновления записи должен пересчитывать время по выбранной дате."""
        appointment_service = AppointmentService(db_session)
        appointment_service.create_appointment(
            telegram_user_id=557,
            client_name="Клиент 7",
            client_phone="+79990000007",
            master_id=masters[0].id,
            service_id=services[0].id,
            appointment_date=datetime(2026, 3, 21, 9, 0, tzinfo=tz),
            duration=60,
        )
        appointment = appointment_service.create_appointment(
            telegram_user_id=558,
            client_name="Клиент 8",
            client_phone="+79990000008",
            master_id=masters[0].id,
            service_id=services[0].id,
            appointment_date=datetime(2026, 3, 20, 13, 0, tzinfo=tz),
            duration=60,
        )

        response = admin_client.put(f"/api/appointments/{appointment.id}", json={
            "telegram_user_id": 558,
            "client_name": "Клиент 8",
            "client_phone": "+79990000008",
            "master_id": masters[0].id,
            "service_id": services[0].id,
            "appointment_date": date(2026, 3, 21).isoformat(),
            "duration": 60,
            "notes": "",
        })

        assert response.status_code == 200
        assert response.json()["appointment_date"].startswith("2026-03-21T10:00:00")
        appointment_service.close()

    def test_create_service_api_creates_service(
        self, admin_client: TestClient, db_session: Session, masters
    ):
        """Админка должна уметь создавать новую услугу без ошибок."""
        response = admin_client.post("/api/services", json={
            "name": "Новый уход",
            "description": "Тестовая услуга",
            "base_price": 1500,
            "is_active": True,
        })

        assert response.status_code == 200
        payload = response.json()
        assert payload["name"] == "Новый уход"
        assert payload["base_price"] == 1500

        created_service = db_session.query(Service).filter(Service.id == payload["id"]).first()
        assert created_service is not None
        assert created_service.name == "Новый уход"

        appointment_service = AppointmentService(db_session)
        available_masters = appointment_service.get_available_masters_for_service(payload["id"])
        assert {master.id for master in available_masters} == {
            master.id for master in masters if master.is_available
        }
        appointment_service.close()

    def test_create_master_api_creates_service_links(
        self, admin_client: TestClient, db_session: Session, services
    ):
        """Новый мастер должен автоматически получать связи с активными услугами."""
        response = admin_client.post("/api/masters", json={
            "name": "Новый мастер",
            "specialty": "Маникюр",
            "is_available": True,
        })

        assert response.status_code == 200
        payload = response.json()
        linked_service_ids = {
            relation.service_id
            for relation in db_session.query(MasterService).filter(
                MasterService.master_id == payload["id"],
                MasterService.is_available == True,
            ).all()
        }
        assert linked_service_ids == {service.id for service in services if service.is_active}

    def test_create_service_api_rejects_blank_name(
        self, admin_client: TestClient
    ):
        """Пустое имя услуги должно отклоняться в API понятной ошибкой."""
        response = admin_client.post("/api/services", json={
            "name": "   ",
            "description": "",
            "base_price": 100,
            "is_active": True,
        })

        assert response.status_code == 400
        assert "Название услуги" in response.json()["detail"]

    def test_appointments_api_hides_cancelled_records_by_default(
        self, admin_client: TestClient, db_session: Session, masters, services, master_services, tz
    ):
        """Отменённые записи не должны возвращаться в основном списке админки."""
        appointment_service = AppointmentService(db_session)
        active_appointment = appointment_service.create_appointment(
            telegram_user_id=559,
            client_name="Клиент 9",
            client_phone="+79990000009",
            master_id=masters[0].id,
            service_id=services[0].id,
            appointment_date=datetime(2026, 3, 22, 9, 0, tzinfo=tz),
            duration=60,
        )
        cancelled_appointment = appointment_service.create_appointment(
            telegram_user_id=560,
            client_name="Клиент 10",
            client_phone="+79990000010",
            master_id=masters[0].id,
            service_id=services[0].id,
            appointment_date=datetime(2026, 3, 22, 10, 30, tzinfo=tz),
            duration=60,
        )
        appointment_service.cancel_appointment(cancelled_appointment.id, is_admin=True)

        response = admin_client.get("/api/appointments")

        assert response.status_code == 200
        appointment_ids = {item["id"] for item in response.json()}
        assert active_appointment.id in appointment_ids
        assert cancelled_appointment.id not in appointment_ids

        appointment_service.close()

    def test_upcoming_appointments_api_hides_cancelled_records(
        self, admin_client: TestClient, db_session: Session, masters, services, master_services, tz
    ):
        """Лайв-список ближайших записей не должен содержать отменённые визиты."""
        appointment_service = AppointmentService(db_session)
        tomorrow = (datetime.now(tz) + timedelta(days=1)).replace(
            hour=10,
            minute=30,
            second=0,
            microsecond=0,
        )
        visible_appointment = appointment_service.create_appointment(
            telegram_user_id=561,
            client_name="Клиент 11",
            client_phone="+79990000011",
            master_id=masters[0].id,
            service_id=services[0].id,
            appointment_date=tomorrow,
            duration=60,
        )
        hidden_appointment = appointment_service.create_appointment(
            telegram_user_id=562,
            client_name="Клиент 12",
            client_phone="+79990000012",
            master_id=masters[0].id,
            service_id=services[0].id,
            appointment_date=tomorrow.replace(hour=12, minute=0),
            duration=60,
        )
        appointment_service.cancel_appointment(hidden_appointment.id, is_admin=True)

        response = admin_client.get("/api/appointments/upcoming")

        assert response.status_code == 200
        appointment_ids = {item["id"] for item in response.json()}
        assert visible_appointment.id in appointment_ids
        assert hidden_appointment.id not in appointment_ids

        appointment_service.close()

    def test_delete_master_api_soft_disables_without_deleting_history(
        self, admin_client: TestClient, db_session: Session, masters, services, master_services, tz
    ):
        """Отключение мастера должно сохранять записи и связи истории."""
        appointment_service = AppointmentService(db_session)
        appointment = appointment_service.create_appointment(
            telegram_user_id=563,
            client_name="Клиент 13",
            client_phone="+79990000013",
            master_id=masters[0].id,
            service_id=services[0].id,
            appointment_date=(datetime.now(tz) + timedelta(days=2)).replace(
                hour=10,
                minute=0,
                second=0,
                microsecond=0,
            ),
            duration=60,
        )

        response = admin_client.delete(f"/api/masters/{masters[0].id}")

        assert response.status_code == 200
        db_session.expire_all()
        assert db_session.query(Appointment).filter(Appointment.id == appointment.id).first() is not None
        db_master = db_session.query(Master).filter(Master.id == masters[0].id).first()
        assert db_master is not None
        assert db_master.is_available is False

        appointment_service.close()

    def test_delete_service_api_soft_disables_without_deleting_history(
        self, admin_client: TestClient, db_session: Session, masters, services, master_services, tz
    ):
        """Отключение услуги должно сохранять записи и саму услугу."""
        appointment_service = AppointmentService(db_session)
        appointment = appointment_service.create_appointment(
            telegram_user_id=564,
            client_name="Клиент 14",
            client_phone="+79990000014",
            master_id=masters[0].id,
            service_id=services[0].id,
            appointment_date=(datetime.now(tz) + timedelta(days=3)).replace(
                hour=10,
                minute=0,
                second=0,
                microsecond=0,
            ),
            duration=60,
        )

        response = admin_client.delete(f"/api/services/{services[0].id}")

        assert response.status_code == 200
        db_session.expire_all()
        assert db_session.query(Appointment).filter(Appointment.id == appointment.id).first() is not None
        db_service = db_session.query(Service).filter(Service.id == services[0].id).first()
        assert db_service is not None
        assert db_service.is_active is False

        appointment_service.close()
