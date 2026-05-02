"""
Сервис уведомлений.
Отправка напоминаний и подтверждений клиентам.
"""
from datetime import datetime, timedelta
import logging
from typing import Callable, Dict, Optional
from zoneinfo import ZoneInfo

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError, TelegramForbiddenError
from sqlalchemy.orm import Session

import config
from database import Appointment, SessionLocal
from services.appointment_service import AppointmentService


logger = logging.getLogger(__name__)
tz = ZoneInfo(config.APP_TIMEZONE)


class NotificationService:
    """Сервис для отправки уведомлений клиентам."""

    def __init__(
        self,
        bot: Optional[Bot] = None,
        session_factory: Callable[[], Session] = SessionLocal,
    ) -> None:
        self.bot = bot
        self.session_factory = session_factory

    def _log_notification(
        self,
        appointment_id: int,
        notification_type: str,
        status: str,
        scheduled_for: Optional[datetime] = None,
        error_message: Optional[str] = None,
        appointment_service: Optional[AppointmentService] = None,
    ) -> None:
        """Логирование уведомления через короткоживущую сессию."""
        own_service = appointment_service is None
        service = appointment_service or AppointmentService(self.session_factory())
        try:
            service.log_notification(
                appointment_id=appointment_id,
                notification_type=notification_type,
                status=status,
                scheduled_for=scheduled_for,
                error_message=error_message,
            )
        finally:
            if own_service:
                service.close()

    async def send_reminder(
        self,
        appointment: Appointment,
        hours_before: int,
        appointment_service: Optional[AppointmentService] = None,
    ) -> bool:
        """
        Отправка напоминания клиенту.
        Возвращает True при успешной отправке.
        """
        if not self.bot or not appointment.telegram_user_id:
            return False

        scheduled_for = appointment.appointment_date - timedelta(hours=hours_before)

        try:
            message = (
                f"🔔 Напоминание о записи!\n\n"
                f"Через {hours_before} ч. у вас запись:\n"
                f"Мастер: {appointment.master.name}\n"
                f"Дата: {appointment.appointment_date.strftime('%d.%m.%Y %H:%M')}\n"
                f"Услуга: {appointment.service.name if appointment.service else 'Не указана'}"
            )

            await self.bot.send_message(appointment.telegram_user_id, message)

            self._log_notification(
                appointment_id=appointment.id,
                notification_type=f"reminder_{hours_before}h",
                status="sent",
                scheduled_for=scheduled_for,
                error_message=None,
                appointment_service=appointment_service,
            )
            logger.info("Отправлено напоминание ID=%s, за %sч", appointment.id, hours_before)
            return True

        except TelegramForbiddenError:
            logger.warning(
                "Пользователь %s заблокировал бота. Напоминание ID=%s не отправлено.",
                appointment.telegram_user_id,
                appointment.id,
            )
            self._log_notification(
                appointment_id=appointment.id,
                notification_type=f"reminder_{hours_before}h",
                status="failed",
                scheduled_for=scheduled_for,
                error_message="Пользователь заблокировал бота",
                appointment_service=appointment_service,
            )
            return False

        except TelegramAPIError as error:
            logger.error("Telegram API error для ID=%s: %s", appointment.id, error)
            self._log_notification(
                appointment_id=appointment.id,
                notification_type=f"reminder_{hours_before}h",
                status="failed",
                scheduled_for=scheduled_for,
                error_message=str(error),
                appointment_service=appointment_service,
            )
            return False

        except Exception as error:
            logger.error("Неожиданная ошибка отправки напоминания ID=%s: %s", appointment.id, error)
            self._log_notification(
                appointment_id=appointment.id,
                notification_type=f"reminder_{hours_before}h",
                status="failed",
                scheduled_for=scheduled_for,
                error_message=str(error),
                appointment_service=appointment_service,
            )
            return False

    async def send_booking_confirmation(self, appointment: Appointment) -> bool:
        """
        Отправка подтверждения записи.
        Возвращает True при успешной отправке.
        """
        if not self.bot or not appointment.telegram_user_id:
            return False

        try:
            message = (
                f"✅ Вы успешно записались!\n\n"
                f"Мастер: {appointment.master.name}\n"
                f"Дата: {appointment.appointment_date.strftime('%d.%m.%Y %H:%M')}\n"
                f"Услуга: {appointment.service.name if appointment.service else 'Не указана'}\n\n"
                f"Отменить запись можно за 24 часа до визита."
            )

            await self.bot.send_message(appointment.telegram_user_id, message)

            self._log_notification(
                appointment_id=appointment.id,
                notification_type="booking_confirmation",
                status="sent",
                scheduled_for=appointment.appointment_date,
                error_message=None,
            )
            logger.info("Отправлено подтверждение записи ID=%s", appointment.id)
            return True

        except TelegramForbiddenError:
            logger.warning(
                "Пользователь %s заблокировал бота. Подтверждение ID=%s не отправлено.",
                appointment.telegram_user_id,
                appointment.id,
            )
            return False

        except TelegramAPIError as error:
            logger.error("Telegram API error для подтверждения ID=%s: %s", appointment.id, error)
            return False

        except Exception as error:
            logger.error("Ошибка отправки подтверждения ID=%s: %s", appointment.id, error)
            return False

    async def send_cancellation_notice(self, appointment: Appointment) -> bool:
        """
        Отправка уведомления об отмене.
        Возвращает True при успешной отправке.
        """
        if not self.bot or not appointment.telegram_user_id:
            return False

        try:
            message = (
                f"❌ Ваша запись отменена\n\n"
                f"Мастер: {appointment.master.name}\n"
                f"Дата: {appointment.appointment_date.strftime('%d.%m.%Y %H:%M')}\n\n"
                f"Запишитесь снова через меню бота"
            )

            await self.bot.send_message(appointment.telegram_user_id, message)

            self._log_notification(
                appointment_id=appointment.id,
                notification_type="cancellation_notice",
                status="sent",
                scheduled_for=appointment.appointment_date,
                error_message=None,
            )
            logger.info("Отправлено уведомление об отмене ID=%s", appointment.id)
            return True

        except TelegramForbiddenError:
            logger.warning(
                "Пользователь %s заблокировал бота. Уведомление об отмене ID=%s не отправлено.",
                appointment.telegram_user_id,
                appointment.id,
            )
            return False

        except TelegramAPIError as error:
            logger.error("Telegram API error для отмены ID=%s: %s", appointment.id, error)
            return False

        except Exception as error:
            logger.error("Ошибка отправки уведомления об отмене ID=%s: %s", appointment.id, error)
            return False

    async def process_reminders(self) -> Dict[str, Dict[str, int]]:
        """
        Обработка и отправка напоминаний.
        Возвращает статистику отправленных уведомлений.
        """
        results: Dict[str, Dict[str, int]] = {
            f"{hours}h": {"sent": 0, "failed": 0}
            for hours in config.REMINDER_HOURS_BEFORE
        }

        appointment_service = AppointmentService()
        try:
            for hours in config.REMINDER_HOURS_BEFORE:
                appointments = appointment_service.get_appointments_for_reminder(hours)
                logger.info(
                    "Найдено %s записей для напоминания за %sч",
                    len(appointments),
                    hours,
                )

                for appointment in appointments:
                    success = await self.send_reminder(
                        appointment,
                        hours,
                        appointment_service=appointment_service,
                    )
                    key = f"{hours}h"
                    if success:
                        results[key]["sent"] += 1
                    else:
                        results[key]["failed"] += 1
        finally:
            appointment_service.close()

        logger.info("Результаты рассылки: %s", results)
        return results

    def close(self) -> None:
        """Закрытие сервиса."""
        return None
