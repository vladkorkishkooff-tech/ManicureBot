"""
Сервис управления отзывами.
Бизнес-логика сбора и просмотра отзывов.
"""
from sqlalchemy.orm import Session
from sqlalchemy import func
from datetime import datetime, timedelta
from typing import List, Optional, Dict, Any
import logging
from zoneinfo import ZoneInfo

from database import Review, Appointment, NotificationLog, SessionLocal, Master
import config


logger = logging.getLogger(__name__)
tz = ZoneInfo(config.APP_TIMEZONE)


class ReviewService:
    """Сервис для управления отзывами клиентов"""

    def __init__(self, db: Optional[Session] = None) -> None:
        self.db = db or SessionLocal()

    def close(self) -> None:
        """Закрытие сессии БД"""
        try:
            self.db.close()
        except Exception as e:
            logger.error(f"Ошибка при закрытии сессии: {e}")

    def get_appointments_for_review_request(self) -> List[Appointment]:
        """
        Получение записей для запроса отзыва.
        
        Критерии:
        - Запись завершена (appointment_date + 2 часа < now)
        - Запись не отменена
        - Отзыв ещё не оставлен
        - Есть telegram_user_id
        """
        now = datetime.now(tz)
        two_hours_ago = now - timedelta(hours=2)

        # Получаем ID записей, на которые уже есть отзывы
        reviewed_ids = {
            r.appointment_id for r in self.db.query(Review).all()
        }
        requested_ids = {
            n.appointment_id for n in self.db.query(NotificationLog).filter(
                NotificationLog.notification_type == "review_request",
                NotificationLog.status == "sent"
            ).all()
        }

        # Получаем подходящие записи
        appointments = self.db.query(Appointment).filter(
            Appointment.appointment_date <= two_hours_ago,
            Appointment.is_cancelled == False,
            Appointment.telegram_user_id.isnot(None)
        ).all()

        # Фильтруем уже получившие отзыв
        return [
            a for a in appointments
            if a.id not in reviewed_ids and a.id not in requested_ids
        ]

    def create_review(
        self,
        appointment_id: int,
        rating: int,
        comment: Optional[str] = None,
        telegram_user_id: Optional[int] = None
    ) -> Review:
        """
        Создание отзыва.
        
        :param appointment_id: ID записи
        :param rating: Оценка 1-5
        :param comment: Комментарий (опционально)
        :param telegram_user_id: ID пользователя для проверки
        :return: Созданный отзыв
        """
        # Проверка: отзыв ещё не оставлен
        existing = self.db.query(Review).filter(
            Review.appointment_id == appointment_id
        ).first()

        if existing:
            raise ValueError("Отзыв на эту запись уже оставлен")

        if rating < 1 or rating > 5:
            raise ValueError("Оценка должна быть от 1 до 5")

        # Проверка: запись существует и принадлежит пользователю
        appointment = self.db.query(Appointment).filter(
            Appointment.id == appointment_id
        ).first()

        if not appointment:
            raise ValueError("Запись не найдена")

        if telegram_user_id and appointment.telegram_user_id != telegram_user_id:
            raise ValueError("Вы не можете оставить отзыв на эту запись")

        if appointment.is_cancelled:
            raise ValueError("Нельзя оставить отзыв на отмененную запись")

        review = Review(
            appointment_id=appointment_id,
            rating=rating,
            comment=comment.strip() if comment else None
        )

        self.db.add(review)
        self.db.commit()
        self.db.refresh(review)

        logger.info(f"Создан отзыв ID={review.id} на запись ID={appointment_id}, оценка={rating}")
        return review

    def get_reviews_for_master(self, master_id: int) -> List[Review]:
        """Получение отзывов для конкретного мастера"""
        return self.db.query(Review).join(Review.appointment).filter(
            Appointment.master_id == master_id
        ).order_by(Review.created_at.desc()).all()

    def get_all_reviews(self, limit: int = 100) -> List[Review]:
        """Получение всех отзывов с ограничением"""
        return self.db.query(Review).join(Review.appointment).order_by(
            Review.created_at.desc()
        ).limit(limit).all()

    def get_average_rating_for_master(self, master_id: int) -> Optional[float]:
        """Получение средней оценки для мастера"""
        result = self.db.query(func.avg(Review.rating)).join(
            Review.appointment
        ).filter(Appointment.master_id == master_id).first()

        return float(result[0]) if result and result[0] else None

    def get_rating_stats(self) -> Dict[str, Any]:
        """
        Получение статистики оценок.
        
        :return: dict с общей средней и по мастерам
        """
        # Общая средняя
        overall_avg = self.db.query(func.avg(Review.rating)).scalar()

        # По мастерам
        masters_stats = self.db.query(
            Master.id,
            Master.name,
            func.avg(Review.rating),
            func.count(Review.id)
        ).join(
            Appointment, Master.appointments
        ).join(
            Appointment.reviews
        ).group_by(Master.id, Master.name).all()

        return {
            "overall_average": float(overall_avg) if overall_avg else None,
            "total_reviews": self.db.query(Review).count(),
            "by_master": [
                {
                    "master_id": m.id,
                    "master_name": m.name,
                    "average_rating": float(m[2]) if m[2] else None,
                    "review_count": m[3]
                }
                for m in masters_stats
            ]
        }
