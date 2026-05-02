"""
Сервис управления записями.
Бизнес-логика создания, отмены и переноса записей.
"""
from datetime import date as date_cls, datetime, time as time_cls, timedelta
from typing import Dict, List, Optional, Tuple
import logging
import time
from zoneinfo import ZoneInfo

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from database import (
    Appointment,
    Client,
    Master,
    MasterService,
    NotificationLog,
    Service,
    SessionLocal,
)
import config


logger = logging.getLogger(__name__)
tz = ZoneInfo(config.APP_TIMEZONE)


class AppointmentService:
    """Сервис для управления записями клиентов."""

    _slots_cache: Dict[Tuple[int, str], Tuple[List[datetime], float]] = {}
    _cache_ttl = 300

    def __init__(self, db: Optional[Session] = None) -> None:
        self.db = db or SessionLocal()

    def close(self) -> None:
        """Закрытие сессии БД."""
        try:
            self.db.close()
        except Exception as e:
            logger.error(f"Ошибка при закрытии сессии: {e}")

    def _normalize_datetime(self, value: datetime) -> datetime:
        """
        Приведение datetime к локальному naive-формату.

        SQLite в проекте хранит naive datetime, поэтому для корректных сравнений
        приводим timezone-aware значения к локальному времени и убираем tzinfo.
        """
        if value.tzinfo is None:
            return value
        return value.astimezone(tz).replace(tzinfo=None)

    def _normalize_date_value(self, value: date_cls | datetime) -> datetime:
        """
        Приведение даты или datetime к началу выбранного дня.

        Используется в сценариях, где пользователь или администратор выбирает
        только дату, а время подбирается автоматически.
        """
        if isinstance(value, datetime):
            normalized = self._normalize_datetime(value)
            return normalized.replace(hour=0, minute=0, second=0, microsecond=0)

        return datetime.combine(value, time_cls.min)

    def _validate_appointment_window(self, appointment_date: datetime, duration: int) -> datetime:
        """
        Валидация окна записи по рабочим часам и шагу слотов.

        :return: Нормализованный datetime записи.
        """
        normalized = self._normalize_datetime(appointment_date)

        if duration <= 0:
            raise ValueError("Длительность записи должна быть положительной")

        if duration % config.SLOT_DURATION_MINUTES != 0:
            raise ValueError(
                f"Длительность должна быть кратна {config.SLOT_DURATION_MINUTES} минутам"
            )

        if normalized.second != 0 or normalized.microsecond != 0:
            raise ValueError("Время записи должно быть указано без секунд")

        if normalized.minute % config.SLOT_DURATION_MINUTES != 0:
            raise ValueError(
                f"Время записи должно быть кратно {config.SLOT_DURATION_MINUTES} минутам"
            )

        work_start = normalized.replace(
            hour=config.WORK_START_HOUR,
            minute=0,
            second=0,
            microsecond=0,
        )
        work_end = normalized.replace(
            hour=config.WORK_END_HOUR,
            minute=0,
            second=0,
            microsecond=0,
        )
        appointment_end = normalized + timedelta(minutes=duration)

        if normalized < work_start:
            raise ValueError("Запись не может начинаться раньше начала рабочего дня")

        if appointment_end > work_end:
            raise ValueError("Запись выходит за пределы рабочего дня")

        return normalized

    def _has_overlapping_appointment(
        self,
        master_id: int,
        appointment_date: datetime,
        duration: int,
        exclude_appointment_id: Optional[int] = None,
    ) -> bool:
        """
        Проверка пересечения по времени с другими активными записями мастера.
        """
        normalized_start = self._normalize_datetime(appointment_date)
        normalized_end = normalized_start + timedelta(minutes=duration)
        day_start = normalized_start.replace(hour=0, minute=0, second=0, microsecond=0)
        day_end = day_start + timedelta(days=1)

        query = self.db.query(Appointment).filter(
            Appointment.master_id == master_id,
            Appointment.appointment_date >= day_start,
            Appointment.appointment_date < day_end,
            Appointment.is_cancelled == False,
        )
        if exclude_appointment_id is not None:
            query = query.filter(Appointment.id != exclude_appointment_id)

        for existing in query.all():
            existing_start = self._normalize_datetime(existing.appointment_date)
            existing_end = existing_start + timedelta(minutes=existing.duration or 60)
            if normalized_start < existing_end and existing_start < normalized_end:
                return True

        return False

    def _invalidate_slots_cache(self, master_id: Optional[int] = None) -> None:
        """
        Инвалидация кэша слотов.

        :param master_id: Если указан - инвалидируем только для этого мастера,
                          иначе - весь кэш.
        """
        if master_id is not None:
            keys_to_delete = [key for key in self._slots_cache if key[0] == master_id]
            for key in keys_to_delete:
                del self._slots_cache[key]
            logger.debug(f"Инвалидирован кэш слотов для мастера ID={master_id}")
            return

        self._slots_cache.clear()
        logger.debug("Инвалидирован весь кэш слотов")

    def _get_cached_slots(self, master_id: int, date: datetime) -> Optional[List[datetime]]:
        """Получение слотов из кэша."""
        cache_key = (master_id, date.strftime("%Y-%m-%d"))
        if cache_key not in self._slots_cache:
            return None

        slots, timestamp = self._slots_cache[cache_key]
        if time.time() - timestamp < self._cache_ttl:
            return slots

        del self._slots_cache[cache_key]
        return None

    def _cache_slots(self, master_id: int, date: datetime, slots: List[datetime]) -> None:
        """Сохранение слотов в кэш."""
        cache_key = (master_id, date.strftime("%Y-%m-%d"))
        self._slots_cache[cache_key] = (slots, time.time())

    def get_available_masters(self) -> List[Master]:
        """Получение списка доступных мастеров."""
        return self.db.query(Master).filter(Master.is_available == True).all()

    def get_available_masters_for_service(self, service_id: int) -> List[Master]:
        """Получение доступных мастеров, которые оказывают выбранную услугу."""
        return (
            self.db.query(Master)
            .join(MasterService, MasterService.master_id == Master.id)
            .filter(
                MasterService.service_id == service_id,
                Master.is_available == True,
                MasterService.is_available == True,
            )
            .order_by(Master.name)
            .all()
        )

    def _get_validated_master_and_service(self, master_id: int, service_id: int) -> Tuple[Master, Service]:
        """Проверка, что мастер и услуга существуют и доступны для записи."""
        service = self.db.query(Service).filter(Service.id == service_id).first()
        if not service:
            raise ValueError(f"Услуга с ID {service_id} не найдена")

        if not service.is_active:
            raise ValueError("Выбранная услуга недоступна для записи")

        master = self.db.query(Master).filter(Master.id == master_id).first()
        if not master:
            raise ValueError(f"Мастер с ID {master_id} не найден")

        if not master.is_available:
            raise ValueError("Выбранный мастер недоступен")

        relation = self.db.query(MasterService).filter(
            MasterService.master_id == master_id,
            MasterService.service_id == service_id,
            MasterService.is_available == True,
        ).first()
        if not relation:
            raise ValueError("Выбранный мастер не оказывает эту услугу")

        return master, service

    def get_available_slots(
        self,
        master_id: int,
        date: datetime,
        service_duration: int = 60,
        exclude_appointment_id: Optional[int] = None,
    ) -> List[datetime]:
        """
        Получение свободных слотов для мастера на дату.
        Возвращает список доступных временных слотов.
        """
        date = self._normalize_datetime(date)

        cached = None
        if exclude_appointment_id is None:
            cached = self._get_cached_slots(master_id, date)

        if cached is not None:
            logger.debug(f"Кэш слотов hit для мастера ID={master_id}, дата={date.date()}")
            return cached

        logger.debug(f"Кэш слотов miss для мастера ID={master_id}, дата={date.date()}")

        day_start = date.replace(hour=0, minute=0, second=0, microsecond=0)
        day_end = day_start + timedelta(days=1)
        query = self.db.query(Appointment).filter(
            Appointment.master_id == master_id,
            Appointment.appointment_date >= day_start,
            Appointment.appointment_date < day_end,
            Appointment.is_cancelled == False,
        )
        if exclude_appointment_id is not None:
            query = query.filter(Appointment.id != exclude_appointment_id)
        existing_appointments = query.all()

        busy_slots: set[datetime] = set()
        for appt in existing_appointments:
            slot_time = appt.appointment_date
            duration = appt.duration or 60
            slots_count = (duration + config.SLOT_DURATION_MINUTES - 1) // config.SLOT_DURATION_MINUTES
            for index in range(slots_count):
                busy_slots.add(slot_time + timedelta(minutes=index * config.SLOT_DURATION_MINUTES))

        available_slots: List[datetime] = []
        current_time = date.replace(hour=config.WORK_START_HOUR, minute=0)
        end_time = date.replace(hour=config.WORK_END_HOUR, minute=0)
        slots_needed = (service_duration + config.SLOT_DURATION_MINUTES - 1) // config.SLOT_DURATION_MINUTES

        while current_time <= end_time - timedelta(minutes=service_duration):
            slot_available = all(
                current_time + timedelta(minutes=index * config.SLOT_DURATION_MINUTES) not in busy_slots
                for index in range(slots_needed)
            )
            if slot_available:
                available_slots.append(current_time)
            current_time += timedelta(minutes=config.SLOT_DURATION_MINUTES)

        if exclude_appointment_id is None:
            self._cache_slots(master_id, date, available_slots)

        return available_slots

    def find_first_available_slot(
        self,
        master_id: int,
        appointment_date: date_cls | datetime,
        service_duration: int = 60,
        exclude_appointment_id: Optional[int] = None,
    ) -> datetime:
        """
        Подбор первого доступного слота мастера на выбранную дату.
        """
        day_start = self._normalize_date_value(appointment_date)
        slots = self.get_available_slots(
            master_id=master_id,
            date=day_start,
            service_duration=service_duration,
            exclude_appointment_id=exclude_appointment_id,
        )
        if not slots:
            raise ValueError("На выбранную дату нет свободных слотов у мастера")
        return slots[0]

    def get_or_create_client(
        self,
        telegram_user_id: Optional[int],
        name: str,
        phone: str,
    ) -> Client:
        """Получение или создание клиента."""
        if telegram_user_id is not None:
            client = self.db.query(Client).filter(Client.telegram_user_id == telegram_user_id).first()
        else:
            client = self.db.query(Client).filter(Client.phone == phone).first()

        if not client:
            client = Client(
                telegram_user_id=telegram_user_id,
                name=name,
                phone=phone,
            )
            self.db.add(client)
            logger.info(f"Создан новый клиент: {name}, telegram_id={telegram_user_id}")
        else:
            client.name = name
            client.phone = phone

        self.db.commit()
        self.db.refresh(client)
        return client

    def create_appointment(
        self,
        telegram_user_id: Optional[int],
        client_name: str,
        client_phone: str,
        master_id: int,
        service_id: int,
        appointment_date: datetime,
        duration: int = 60,
        notes: Optional[str] = None,
    ) -> Appointment:
        """
        Создание новой записи с явно указанным временем.
        """
        self._get_validated_master_and_service(master_id, service_id)
        appointment_date = self._validate_appointment_window(appointment_date, duration)

        client = self.get_or_create_client(telegram_user_id, client_name, client_phone)

        if self._has_overlapping_appointment(master_id, appointment_date, duration):
            raise ValueError("Этот слот уже занят")

        appointment = Appointment(
            client_id=client.id,
            client_name=client_name,
            client_phone=client_phone,
            telegram_user_id=telegram_user_id,
            master_id=master_id,
            service_id=service_id,
            appointment_date=appointment_date,
            duration=duration,
            notes=notes or "",
            is_confirmed=True,
            is_cancelled=False,
        )

        self.db.add(appointment)
        try:
            self.db.commit()
            self._invalidate_slots_cache(master_id)
        except IntegrityError as e:
            self.db.rollback()
            logger.error(f"IntegrityError при создании записи: {e}")
            raise ValueError("Этот слот уже занят (одновременная запись)") from e

        self.db.refresh(appointment)
        logger.info(f"Создана запись ID={appointment.id} на {appointment_date}")
        return appointment

    def create_appointment_for_date(
        self,
        telegram_user_id: Optional[int],
        client_name: str,
        client_phone: str,
        master_id: int,
        service_id: int,
        appointment_date: date_cls | datetime,
        duration: int = 60,
        notes: Optional[str] = None,
    ) -> Appointment:
        """
        Создание записи с автоматическим подбором времени по выбранной дате.
        """
        slot = self.find_first_available_slot(
            master_id=master_id,
            appointment_date=appointment_date,
            service_duration=duration,
        )
        return self.create_appointment(
            telegram_user_id=telegram_user_id,
            client_name=client_name,
            client_phone=client_phone,
            master_id=master_id,
            service_id=service_id,
            appointment_date=slot,
            duration=duration,
            notes=notes,
        )

    def update_appointment(
        self,
        appointment_id: int,
        client_name: str,
        client_phone: str,
        master_id: int,
        service_id: int,
        appointment_date: datetime,
        duration: int = 60,
        notes: Optional[str] = None,
        telegram_user_id: Optional[int] = None,
    ) -> Appointment:
        """
        Полное обновление записи через единый сервисный слой.
        """
        appointment = self.db.query(Appointment).filter(Appointment.id == appointment_id).first()
        if not appointment:
            raise ValueError("Запись не найдена")

        if appointment.is_cancelled:
            raise ValueError("Нельзя редактировать отмененную запись")

        old_master_id = appointment.master_id
        self._get_validated_master_and_service(master_id, service_id)
        normalized_date = self._validate_appointment_window(appointment_date, duration)

        if self._has_overlapping_appointment(
            master_id,
            normalized_date,
            duration,
            exclude_appointment_id=appointment_id,
        ):
            raise ValueError("Новый слот уже занят")

        client = self.get_or_create_client(telegram_user_id, client_name, client_phone)

        appointment.client_id = client.id
        appointment.client_name = client_name
        appointment.client_phone = client_phone
        appointment.telegram_user_id = telegram_user_id
        appointment.master_id = master_id
        appointment.service_id = service_id
        appointment.appointment_date = normalized_date
        appointment.duration = duration
        appointment.notes = notes or ""

        self.db.commit()
        self.db.refresh(appointment)

        self._invalidate_slots_cache(old_master_id)
        if old_master_id != master_id:
            self._invalidate_slots_cache(master_id)

        logger.info(f"Обновлена запись ID={appointment_id}")
        return appointment

    def update_appointment_for_date(
        self,
        appointment_id: int,
        client_name: str,
        client_phone: str,
        master_id: int,
        service_id: int,
        appointment_date: date_cls | datetime,
        duration: int = 60,
        notes: Optional[str] = None,
        telegram_user_id: Optional[int] = None,
    ) -> Appointment:
        """
        Обновление записи с автоматическим подбором времени по выбранной дате.
        """
        slot = self.find_first_available_slot(
            master_id=master_id,
            appointment_date=appointment_date,
            service_duration=duration,
            exclude_appointment_id=appointment_id,
        )
        return self.update_appointment(
            appointment_id=appointment_id,
            client_name=client_name,
            client_phone=client_phone,
            master_id=master_id,
            service_id=service_id,
            appointment_date=slot,
            duration=duration,
            notes=notes,
            telegram_user_id=telegram_user_id,
        )

    def get_client_appointments(self, telegram_user_id: int) -> List[Appointment]:
        """Получение будущих активных записей клиента."""
        now = datetime.now(tz).replace(tzinfo=None)
        return self.db.query(Appointment).filter(
            Appointment.telegram_user_id == telegram_user_id,
            Appointment.is_cancelled == False,
            Appointment.appointment_date >= now,
        ).order_by(Appointment.appointment_date).all()

    def cancel_appointment(
        self,
        appointment_id: int,
        telegram_user_id: Optional[int] = None,
        is_admin: bool = False,
        min_hours_before: int = 1,
    ) -> bool:
        """
        Отмена записи.
        """
        query = self.db.query(Appointment).filter(Appointment.id == appointment_id)
        if telegram_user_id:
            query = query.filter(Appointment.telegram_user_id == telegram_user_id)

        appointment = query.first()
        if not appointment:
            return False

        if not is_admin:
            now = datetime.now(tz)
            appt_date = appointment.appointment_date
            if appt_date.tzinfo is None:
                appt_date = appt_date.replace(tzinfo=tz)
            time_until_appointment = appt_date - now
            if time_until_appointment.total_seconds() < min_hours_before * 3600:
                logger.warning(
                    f"Попытка отмены записи ID={appointment_id} менее чем за "
                    f"{min_hours_before} ч до визита. Осталось: {time_until_appointment}"
                )
                raise ValueError(
                    f"Отмена возможна не менее чем за {min_hours_before} час(а/ов) до визита"
                )

        appointment.is_cancelled = True
        self.db.commit()
        self._invalidate_slots_cache(appointment.master_id)
        logger.info(f"Отменена запись ID={appointment_id}")
        return True

    def reschedule_appointment(
        self,
        appointment_id: int,
        new_date: datetime,
        telegram_user_id: Optional[int] = None,
    ) -> Appointment:
        """
        Перенос записи на новое время.
        Возвращает обновлённую запись.
        """
        query = self.db.query(Appointment).filter(Appointment.id == appointment_id)
        if telegram_user_id:
            query = query.filter(Appointment.telegram_user_id == telegram_user_id)

        appointment = query.first()
        if not appointment:
            raise ValueError("Запись не найдена")

        normalized_new_date = self._validate_appointment_window(new_date, appointment.duration or 60)

        if self._has_overlapping_appointment(
            appointment.master_id,
            normalized_new_date,
            appointment.duration or 60,
            exclude_appointment_id=appointment_id,
        ):
            raise ValueError("Новый слот уже занят")

        appointment.appointment_date = normalized_new_date
        self.db.commit()
        self._invalidate_slots_cache(appointment.master_id)
        self.db.refresh(appointment)

        logger.info(f"Перенесена запись ID={appointment_id} на {normalized_new_date}")
        return appointment

    def reschedule_appointment_to_date(
        self,
        appointment_id: int,
        new_date: date_cls | datetime,
        telegram_user_id: Optional[int] = None,
    ) -> Appointment:
        """
        Перенос записи на выбранную дату с автоматическим подбором времени.
        """
        query = self.db.query(Appointment).filter(Appointment.id == appointment_id)
        if telegram_user_id:
            query = query.filter(Appointment.telegram_user_id == telegram_user_id)

        appointment = query.first()
        if not appointment:
            raise ValueError("Запись не найдена")

        slot = self.find_first_available_slot(
            master_id=appointment.master_id,
            appointment_date=new_date,
            service_duration=appointment.duration or 60,
            exclude_appointment_id=appointment_id,
        )
        return self.reschedule_appointment(appointment_id, slot, telegram_user_id)

    def get_appointments_for_reminder(self, hours_before: int) -> List[Appointment]:
        """
        Получение записей для напоминания.
        Возвращает записи, до которых осталось hours_before часов.
        """
        now = datetime.now(tz)

        notified_ids = {
            item.appointment_id
            for item in self.db.query(NotificationLog).filter(
                NotificationLog.notification_type == f"reminder_{hours_before}h",
                NotificationLog.status == "sent",
            ).all()
        }

        window_start = now + timedelta(hours=hours_before - 0.5)
        window_end = now + timedelta(hours=hours_before + 0.5)

        appointments = self.db.query(Appointment).filter(
            Appointment.appointment_date >= window_start,
            Appointment.appointment_date <= window_end,
            Appointment.is_cancelled == False,
            Appointment.is_confirmed == True,
            Appointment.telegram_user_id.isnot(None),
        ).all()

        return [appointment for appointment in appointments if appointment.id not in notified_ids]

    def log_notification(
        self,
        appointment_id: int,
        notification_type: str,
        status: str,
        scheduled_for: Optional[datetime] = None,
        error_message: Optional[str] = None,
    ) -> None:
        """
        Логирование отправки уведомления.
        """
        now = datetime.now(tz)
        log = NotificationLog(
            appointment_id=appointment_id,
            notification_type=notification_type,
            scheduled_for=scheduled_for or now,
            sent_at=now if status == "sent" else None,
            status=status,
            error_message=error_message,
        )
        self.db.add(log)
        self.db.commit()
        logger.info(
            f"Записано уведомление ID={appointment_id}, тип={notification_type}, статус={status}"
        )
