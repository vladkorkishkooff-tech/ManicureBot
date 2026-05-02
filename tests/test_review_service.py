"""
Тесты сервиса отзывов.
"""
from datetime import datetime, timedelta

import pytest
from sqlalchemy.orm import Session

from database import NotificationLog
from services.appointment_service import AppointmentService
from services.review_service import ReviewService


class TestReviewService:
    """Тесты ReviewService"""

    def test_get_appointments_for_review_request_skips_already_requested(
        self, db_session: Session, masters, services, master_services, tz
    ):
        """Не отправляем повторный запрос отзыва по уже обработанной записи"""
        appointment_service = AppointmentService(db=db_session)
        review_service = ReviewService(db=db_session)

        appointment = appointment_service.create_appointment(
            telegram_user_id=12345,
            client_name="Тест Клиент",
            client_phone="+79991234567",
            master_id=masters[0].id,
            service_id=services[0].id,
            appointment_date=(datetime.now(tz) - timedelta(days=1)).replace(
                hour=12,
                minute=0,
                second=0,
                microsecond=0
            ),
            duration=60
        )
        db_session.add(NotificationLog(
            appointment_id=appointment.id,
            notification_type="review_request",
            scheduled_for=datetime.now(tz),
            sent_at=datetime.now(tz),
            status="sent"
        ))
        db_session.commit()

        appointments = review_service.get_appointments_for_review_request()

        assert appointment.id not in [item.id for item in appointments]
        review_service.close()
        appointment_service.close()

    def test_create_review_rejects_invalid_rating(
        self, db_session: Session, masters, services, master_services, tz
    ):
        """Оценка отзыва должна быть в диапазоне 1-5"""
        appointment_service = AppointmentService(db=db_session)
        review_service = ReviewService(db=db_session)

        appointment = appointment_service.create_appointment(
            telegram_user_id=12345,
            client_name="Тест Клиент",
            client_phone="+79991234567",
            master_id=masters[0].id,
            service_id=services[0].id,
            appointment_date=(datetime.now(tz) - timedelta(days=1)).replace(
                hour=12,
                minute=0,
                second=0,
                microsecond=0
            ),
            duration=60
        )

        with pytest.raises(ValueError, match="Оценка должна быть от 1 до 5"):
            review_service.create_review(
                appointment_id=appointment.id,
                rating=6,
                telegram_user_id=12345
            )

        review_service.close()
        appointment_service.close()
