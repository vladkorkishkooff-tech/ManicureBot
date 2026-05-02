"""
Планировщик задач для отправки напоминаний и запросов отзывов.
Использует глобальный notification_service из main.py
"""
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger
import logging

from bot_init import bot
from runtime_context import get_notification_service
from services.appointment_service import AppointmentService
from services.review_service import ReviewService


logger = logging.getLogger(__name__)


class Scheduler:
    """Класс планировщика задач"""

    def __init__(self) -> None:
        self.scheduler = AsyncIOScheduler()

    def init(self) -> None:
        """Инициализация планировщика"""
        # Напоминания о записях
        self.scheduler.add_job(
            self._send_reminders_job,
            IntervalTrigger(minutes=30),
            id="send_reminders",
            replace_existing=True
        )
        # Запросы отзывов
        self.scheduler.add_job(
            self._request_reviews_job,
            IntervalTrigger(minutes=30),
            id="request_reviews",
            replace_existing=True
        )
        logger.info("Планировщик инициализирован (напоминания + отзывы, интервал 30 минут)")

    async def _send_reminders_job(self) -> None:
        """Задача отправки напоминаний"""
        notification_service = get_notification_service()
        if notification_service:
            try:
                results = await notification_service.process_reminders()
                logger.info(f"Напоминания отправлены: {results}")
            except Exception as e:
                logger.error(f"Ошибка при отправке напоминаний: {e}")

    async def _request_reviews_job(self) -> None:
        """Задача запроса отзывов"""
        review_service = ReviewService()
        try:
            try:
                appointments = review_service.get_appointments_for_review_request()
                logger.info(f"Найдено {len(appointments)} записей для запроса отзыва")
                appointment_service = AppointmentService(review_service.db)

                for appointment in appointments:
                    try:
                        from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
                        
                        keyboard = InlineKeyboardMarkup(inline_keyboard=[
                            [InlineKeyboardButton(text="⭐⭐⭐⭐⭐", callback_data=f"review_{appointment.id}_5")],
                            [InlineKeyboardButton(text="⭐⭐⭐⭐", callback_data=f"review_{appointment.id}_4")],
                            [InlineKeyboardButton(text="⭐⭐⭐", callback_data=f"review_{appointment.id}_3")],
                            [InlineKeyboardButton(text="⭐⭐", callback_data=f"review_{appointment.id}_2")],
                            [InlineKeyboardButton(text="⭐", callback_data=f"review_{appointment.id}_1")],
                        ])

                        message = (
                            f"💬 Как прошёл ваш визит?\n\n"
                            f"Мастер: {appointment.master.name}\n"
                            f"Услуга: {appointment.service.name if appointment.service else 'Не указана'}\n\n"
                            f"Пожалуйста, оцените качество обслуживания:"
                        )

                        await bot.send_message(
                            appointment.telegram_user_id,
                            message,
                            reply_markup=keyboard
                        )
                        appointment_service.log_notification(
                            appointment_id=appointment.id,
                            notification_type="review_request",
                            status="sent"
                        )
                        logger.info(f"Отправлен запрос отзыва для записи ID={appointment.id}")

                    except Exception as e:
                        appointment_service.log_notification(
                            appointment_id=appointment.id,
                            notification_type="review_request",
                            status="failed",
                            error_message=str(e)
                        )
                        logger.error(f"Ошибка отправки запроса отзыва для записи ID={appointment.id}: {e}")

            except Exception as e:
                logger.error(f"Ошибка при запросе отзывов: {e}")
        finally:
            review_service.close()

    def start(self) -> None:
        """Запуск планировщика"""
        self.scheduler.start()
        logger.info("Планировщик запущен")

    def shutdown(self) -> None:
        """Остановка планировщика"""
        if self.scheduler.running:
            self.scheduler.shutdown()
            logger.info("Планировщик остановлен")
        else:
            logger.info("Планировщик не был запущен")


scheduler = Scheduler()
