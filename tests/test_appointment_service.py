"""
Тесты сервиса записей.
"""
import pytest
from datetime import date, datetime, timedelta
from sqlalchemy.orm import Session

from services.appointment_service import AppointmentService
from database import Master, Service, Client, Appointment


class TestAppointmentService:
    """Тесты AppointmentService"""

    def test_get_available_masters(self, db_session: Session, masters):
        """Получение доступных мастеров"""
        service = AppointmentService(db=db_session)
        available = service.get_available_masters()
        
        # Только доступные мастера (is_available=True)
        assert len(available) == 2
        assert all(m.is_available for m in available)
        service.close()

    def test_get_available_masters_for_service(
        self, db_session: Session, masters, services, master_services
    ):
        """Получение мастеров, доступных для конкретной услуги"""
        relation = next(
            rel for rel in master_services
            if rel.master_id == masters[1].id and rel.service_id == services[0].id
        )
        relation.is_available = False
        db_session.commit()

        service = AppointmentService(db=db_session)
        available = service.get_available_masters_for_service(services[0].id)

        assert [master.id for master in available] == [masters[0].id]
        service.close()

    def test_create_appointment(
        self, db_session: Session, masters, services, master_services, tz
    ):
        """Создание записи"""
        service = AppointmentService(db=db_session)
        
        appointment_date = datetime(2026, 3, 20, 9, 0, tzinfo=tz)
        
        appointment = service.create_appointment(
            telegram_user_id=12345,
            client_name="Тест Клиент",
            client_phone="+79991234567",
            master_id=masters[0].id,
            service_id=services[0].id,
            appointment_date=appointment_date,
            duration=60
        )
        
        assert appointment.id is not None
        assert appointment.client_name == "Тест Клиент"
        assert appointment.master_id == masters[0].id
        assert appointment.service_id == services[0].id
        assert appointment.is_confirmed is True
        assert appointment.is_cancelled is False
        
        service.close()

    def test_find_first_available_slot_skips_busy_time(
        self, db_session: Session, masters, services, master_services, tz
    ):
        """Автоподбор времени должен брать первое свободное окно мастера."""
        service = AppointmentService(db=db_session)

        service.create_appointment(
            telegram_user_id=12345,
            client_name="Клиент 1",
            client_phone="+79991234567",
            master_id=masters[0].id,
            service_id=services[0].id,
            appointment_date=datetime(2026, 3, 20, 9, 0, tzinfo=tz),
            duration=60
        )

        slot = service.find_first_available_slot(
            master_id=masters[0].id,
            appointment_date=date(2026, 3, 20),
            service_duration=60
        )

        assert slot.hour == 10
        assert slot.minute == 0
        service.close()

    def test_create_appointment_for_date_assigns_first_free_slot(
        self, db_session: Session, masters, services, master_services, tz
    ):
        """Создание записи по дате должно назначать первое свободное время автоматически."""
        service = AppointmentService(db=db_session)

        service.create_appointment(
            telegram_user_id=12345,
            client_name="Клиент 1",
            client_phone="+79991234567",
            master_id=masters[0].id,
            service_id=services[0].id,
            appointment_date=datetime(2026, 3, 20, 9, 0, tzinfo=tz),
            duration=60
        )

        appointment = service.create_appointment_for_date(
            telegram_user_id=67890,
            client_name="Клиент 2",
            client_phone="+79991234568",
            master_id=masters[0].id,
            service_id=services[0].id,
            appointment_date=date(2026, 3, 20),
            duration=60
        )

        assert appointment.appointment_date.hour == 10
        assert appointment.appointment_date.minute == 0
        service.close()

    def test_create_appointment_duplicate_slot(
        self, db_session: Session, masters, services, master_services, tz
    ):
        """Создание записи на занятый слот"""
        service = AppointmentService(db=db_session)
        
        appointment_date = datetime(2026, 3, 20, 9, 0, tzinfo=tz)
        
        # Создаём первую запись
        service.create_appointment(
            telegram_user_id=12345,
            client_name="Клиент 1",
            client_phone="+79991234567",
            master_id=masters[0].id,
            service_id=services[0].id,
            appointment_date=appointment_date,
            duration=60
        )
        
        # Попытка создать вторую на то же время
        with pytest.raises(ValueError, match="слот уже занят"):
            service.create_appointment(
                telegram_user_id=67890,
                client_name="Клиент 2",
                client_phone="+79991234568",
                master_id=masters[0].id,
                service_id=services[0].id,
                appointment_date=appointment_date,
                duration=60
        )
        
        service.close()

    def test_cancel_rebook_same_slot_and_cancel_again(
        self, db_session: Session, masters, services, master_services, tz
    ):
        """Повторная отмена переиспользованного слота не должна конфликтовать с историей."""
        service = AppointmentService(db=db_session)

        appointment_date = datetime(2026, 3, 20, 9, 0, tzinfo=tz)
        first = service.create_appointment(
            telegram_user_id=12345,
            client_name="Клиент 1",
            client_phone="+79991234567",
            master_id=masters[0].id,
            service_id=services[0].id,
            appointment_date=appointment_date,
            duration=60
        )
        assert service.cancel_appointment(first.id, is_admin=True) is True

        second = service.create_appointment(
            telegram_user_id=67890,
            client_name="Клиент 2",
            client_phone="+79991234568",
            master_id=masters[0].id,
            service_id=services[0].id,
            appointment_date=appointment_date,
            duration=60
        )

        assert service.cancel_appointment(second.id, is_admin=True) is True
        db_session.refresh(first)
        db_session.refresh(second)
        assert first.is_cancelled is True
        assert second.is_cancelled is True

        service.close()

    def test_create_appointment_rejects_overlapping_slot(
        self, db_session: Session, masters, services, master_services, tz
    ):
        """Создание записи, пересекающейся по времени с существующей"""
        service = AppointmentService(db=db_session)

        start = datetime(2026, 3, 20, 9, 0, tzinfo=tz)
        service.create_appointment(
            telegram_user_id=12345,
            client_name="Клиент 1",
            client_phone="+79991234567",
            master_id=masters[0].id,
            service_id=services[0].id,
            appointment_date=start,
            duration=120
        )

        with pytest.raises(ValueError, match="слот уже занят"):
            service.create_appointment(
                telegram_user_id=67890,
                client_name="Клиент 2",
                client_phone="+79991234568",
                master_id=masters[0].id,
                service_id=services[0].id,
                appointment_date=datetime(2026, 3, 20, 9, 30, tzinfo=tz),
                duration=60
            )

        service.close()

    def test_cancel_appointment(
        self, db_session: Session, masters, services, master_services, tz
    ):
        """Отмена записи"""
        service = AppointmentService(db=db_session)
        
        # Создаём запись на завтра в валидный рабочий слот
        tomorrow = datetime.now(tz) + timedelta(days=1)
        appointment_date = tomorrow.replace(hour=9, minute=0, second=0, microsecond=0)
        appointment = service.create_appointment(
            telegram_user_id=12345,
            client_name="Тест Клиент",
            client_phone="+79991234567",
            master_id=masters[0].id,
            service_id=services[0].id,
            appointment_date=appointment_date,
            duration=60
        )
        
        # Отменяем
        result = service.cancel_appointment(appointment.id, telegram_user_id=12345)
        
        assert result is True
        
        # Проверяем, что запись отменена
        db_session.refresh(appointment)
        assert appointment.is_cancelled is True
        
        service.close()

    def test_cancel_appointment_too_late(
        self, db_session: Session, masters, services, master_services, tz
    ):
        """Отмена записи менее чем за 1 час"""
        service = AppointmentService(db=db_session)
        
        # Для этого кейса время визита важно сильнее, чем валидность слота,
        # поэтому создаём запись напрямую в БД рядом с текущим временем.
        now = datetime.now(tz)
        appointment = Appointment(
            telegram_user_id=12345,
            client_name="Тест Клиент",
            client_phone="+79991234567",
            master_id=masters[0].id,
            service_id=services[0].id,
            appointment_date=now + timedelta(minutes=30),
            duration=60,
            is_confirmed=True,
            is_cancelled=False
        )
        db_session.add(appointment)
        db_session.commit()
        db_session.refresh(appointment)
        
        # Попытка отменить менее чем за 1 час
        with pytest.raises(ValueError, match="не менее чем за 1 час"):
            service.cancel_appointment(
                appointment.id,
                telegram_user_id=12345,
                is_admin=False,
                min_hours_before=1
            )
        
        service.close()

    def test_cancel_appointment_admin(
        self, db_session: Session, masters, services, master_services, tz
    ):
        """Отмена записи админом без ограничений"""
        service = AppointmentService(db=db_session)
        
        now = datetime.now(tz)
        appointment = Appointment(
            telegram_user_id=12345,
            client_name="Тест Клиент",
            client_phone="+79991234567",
            master_id=masters[0].id,
            service_id=services[0].id,
            appointment_date=now + timedelta(minutes=30),
            duration=60,
            is_confirmed=True,
            is_cancelled=False
        )
        db_session.add(appointment)
        db_session.commit()
        db_session.refresh(appointment)
        
        # Админ может отменить
        result = service.cancel_appointment(
            appointment.id,
            is_admin=True
        )
        
        assert result is True
        service.close()

    def test_reschedule_appointment(
        self, db_session: Session, masters, services, master_services, tz
    ):
        """Перенос записи"""
        service = AppointmentService(db=db_session)
        
        # Создаём запись
        appointment_date = datetime(2026, 3, 20, 9, 0, tzinfo=tz)
        appointment = service.create_appointment(
            telegram_user_id=12345,
            client_name="Тест Клиент",
            client_phone="+79991234567",
            master_id=masters[0].id,
            service_id=services[0].id,
            appointment_date=appointment_date,
            duration=60
        )
        
        # Переносим
        new_date = datetime(2026, 3, 21, 9, 0, tzinfo=tz)
        rescheduled = service.reschedule_appointment(
            appointment.id,
            new_date,
            telegram_user_id=12345
        )
        
        # Сравниваем с учётом что SQLite не хранит timezone
        assert rescheduled.appointment_date.year == new_date.year
        assert rescheduled.appointment_date.month == new_date.month
        assert rescheduled.appointment_date.day == new_date.day
        assert rescheduled.appointment_date.hour == new_date.hour
        service.close()

    def test_reschedule_appointment_rejects_overlapping_slot(
        self, db_session: Session, masters, services, master_services, tz
    ):
        """Перенос записи на занятый интервал"""
        service = AppointmentService(db=db_session)

        service.create_appointment(
            telegram_user_id=12345,
            client_name="Клиент 1",
            client_phone="+79991234567",
            master_id=masters[0].id,
            service_id=services[0].id,
            appointment_date=datetime(2026, 3, 20, 9, 0, tzinfo=tz),
            duration=120
        )
        appointment = service.create_appointment(
            telegram_user_id=67890,
            client_name="Клиент 2",
            client_phone="+79991234568",
            master_id=masters[0].id,
            service_id=services[0].id,
            appointment_date=datetime(2026, 3, 20, 12, 0, tzinfo=tz),
            duration=60
        )

        with pytest.raises(ValueError, match="слот уже занят"):
            service.reschedule_appointment(
                appointment.id,
                datetime(2026, 3, 20, 10, 0, tzinfo=tz),
                telegram_user_id=67890
            )

        service.close()

    def test_update_appointment(
        self, db_session: Session, masters, services, master_services, tz
    ):
        """Полное обновление записи через сервисный слой"""
        service = AppointmentService(db=db_session)

        appointment = service.create_appointment(
            telegram_user_id=12345,
            client_name="Клиент 1",
            client_phone="+79991234567",
            master_id=masters[0].id,
            service_id=services[0].id,
            appointment_date=datetime(2026, 3, 20, 9, 0, tzinfo=tz),
            duration=60
        )

        updated = service.update_appointment(
            appointment_id=appointment.id,
            telegram_user_id=12345,
            client_name="Клиент Обновлен",
            client_phone="+79990000000",
            master_id=masters[0].id,
            service_id=services[1].id,
            appointment_date=datetime(2026, 3, 20, 11, 0, tzinfo=tz),
            duration=90,
            notes="Комментарий"
        )

        assert updated.client_name == "Клиент Обновлен"
        assert updated.client_phone == "+79990000000"
        assert updated.service_id == services[1].id
        assert updated.duration == 90
        assert updated.notes == "Комментарий"
        service.close()

    def test_update_appointment_rejects_overlapping_slot(
        self, db_session: Session, masters, services, master_services, tz
    ):
        """Обновление записи не должно позволять занять уже занятый интервал"""
        service = AppointmentService(db=db_session)

        service.create_appointment(
            telegram_user_id=12345,
            client_name="Клиент 1",
            client_phone="+79991234567",
            master_id=masters[0].id,
            service_id=services[0].id,
            appointment_date=datetime(2026, 3, 20, 9, 0, tzinfo=tz),
            duration=120
        )
        appointment = service.create_appointment(
            telegram_user_id=67890,
            client_name="Клиент 2",
            client_phone="+79991234568",
            master_id=masters[0].id,
            service_id=services[0].id,
            appointment_date=datetime(2026, 3, 20, 12, 0, tzinfo=tz),
            duration=60
        )

        with pytest.raises(ValueError, match="слот уже занят"):
            service.update_appointment(
                appointment_id=appointment.id,
                telegram_user_id=67890,
                client_name="Клиент 2",
                client_phone="+79991234568",
                master_id=masters[0].id,
                service_id=services[0].id,
                appointment_date=datetime(2026, 3, 20, 10, 0, tzinfo=tz),
                duration=60
            )

        service.close()

    def test_update_appointment_for_date_assigns_first_free_slot(
        self, db_session: Session, masters, services, master_services, tz
    ):
        """Обновление записи по дате должно пересчитывать время автоматически."""
        service = AppointmentService(db=db_session)

        service.create_appointment(
            telegram_user_id=12345,
            client_name="Клиент 1",
            client_phone="+79991234567",
            master_id=masters[0].id,
            service_id=services[0].id,
            appointment_date=datetime(2026, 3, 21, 9, 0, tzinfo=tz),
            duration=60
        )
        appointment = service.create_appointment(
            telegram_user_id=67890,
            client_name="Клиент 2",
            client_phone="+79991234568",
            master_id=masters[0].id,
            service_id=services[0].id,
            appointment_date=datetime(2026, 3, 20, 14, 0, tzinfo=tz),
            duration=60
        )

        updated = service.update_appointment_for_date(
            appointment_id=appointment.id,
            telegram_user_id=67890,
            client_name="Клиент 2",
            client_phone="+79991234568",
            master_id=masters[0].id,
            service_id=services[0].id,
            appointment_date=date(2026, 3, 21),
            duration=60
        )

        assert updated.appointment_date.hour == 10
        assert updated.appointment_date.minute == 0
        service.close()

    def test_get_client_appointments(
        self, db_session: Session, masters, services, master_services, tz
    ):
        """Получение будущих записей клиента"""
        service = AppointmentService(db=db_session)
        
        telegram_id = 99999  # Уникальный ID для изоляции тестов
        
        # Создаём две записи для одного клиента
        for offset in [1, 2]:
            appointment_date = (datetime.now(tz) + timedelta(days=offset)).replace(
                hour=9,
                minute=0,
                second=0,
                microsecond=0,
            )
            service.create_appointment(
                telegram_user_id=telegram_id,
                client_name="Тест Клиент",
                client_phone="+79991234567",
                master_id=masters[0].id,
                service_id=services[0].id,
                appointment_date=appointment_date,
                duration=60
            )
        
        # Получаем записи
        appointments = service.get_client_appointments(telegram_id)
        
        assert len(appointments) == 2
        service.close()

    def test_get_client_appointments_hides_past_records(
        self, db_session: Session, masters, services, master_services, tz
    ):
        """Прошедшие визиты не должны отображаться клиенту как активные."""
        service = AppointmentService(db=db_session)
        telegram_id = 100001

        db_session.add(Appointment(
            telegram_user_id=telegram_id,
            client_name="Тест Клиент",
            client_phone="+79991234567",
            master_id=masters[0].id,
            service_id=services[0].id,
            appointment_date=(datetime.now(tz) - timedelta(days=1)).replace(tzinfo=None),
            duration=60,
            is_confirmed=True,
            is_cancelled=False,
        ))
        db_session.commit()

        future = service.create_appointment(
            telegram_user_id=telegram_id,
            client_name="Тест Клиент",
            client_phone="+79991234567",
            master_id=masters[0].id,
            service_id=services[0].id,
            appointment_date=(datetime.now(tz) + timedelta(days=1)).replace(
                hour=10,
                minute=0,
                second=0,
                microsecond=0,
            ),
            duration=60,
        )

        appointments = service.get_client_appointments(telegram_id)

        assert [appointment.id for appointment in appointments] == [future.id]
        service.close()

    def test_reschedule_appointment_to_date_assigns_first_free_slot(
        self, db_session: Session, masters, services, master_services, tz
    ):
        """Перенос по дате должен автоматически подбирать новое время."""
        service = AppointmentService(db=db_session)

        service.create_appointment(
            telegram_user_id=11111,
            client_name="Клиент 1",
            client_phone="+79990000001",
            master_id=masters[0].id,
            service_id=services[0].id,
            appointment_date=datetime(2026, 3, 22, 9, 0, tzinfo=tz),
            duration=60
        )
        appointment = service.create_appointment(
            telegram_user_id=22222,
            client_name="Клиент 2",
            client_phone="+79990000002",
            master_id=masters[0].id,
            service_id=services[0].id,
            appointment_date=datetime(2026, 3, 20, 11, 0, tzinfo=tz),
            duration=60
        )

        rescheduled = service.reschedule_appointment_to_date(
            appointment_id=appointment.id,
            new_date=date(2026, 3, 22),
            telegram_user_id=22222
        )

        assert rescheduled.appointment_date.hour == 10
        assert rescheduled.appointment_date.minute == 0
        service.close()
