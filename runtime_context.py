"""
Runtime-контекст приложения.
Хранит только инфраструктурные singleton-сервисы без бизнес-логики.
"""
from typing import Optional, TYPE_CHECKING


if TYPE_CHECKING:
    from services.notification_service import NotificationService


_notification_service: Optional["NotificationService"] = None


def set_notification_service(service: Optional["NotificationService"]) -> None:
    """Установить глобальный экземпляр notification_service."""
    global _notification_service
    _notification_service = service


def get_notification_service() -> Optional["NotificationService"]:
    """Получить глобальный экземпляр notification_service."""
    return _notification_service
