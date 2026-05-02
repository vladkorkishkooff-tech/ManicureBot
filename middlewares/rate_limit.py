"""
Middleware для rate limiting.
Ограничивает количество сообщений от пользователя в минуту.
"""
from aiogram import BaseMiddleware
from aiogram.types import Message, CallbackQuery
from typing import Callable, Dict, Any, Awaitable, Union
from datetime import datetime, timedelta
from collections import defaultdict
import logging


logger = logging.getLogger(__name__)

# Тип для обработчика
Handler = Callable[[Union[Message, CallbackQuery], Dict[str, Any]], Awaitable[Any]]


class RateLimitMiddleware(BaseMiddleware):
    """
    Middleware для ограничения частоты сообщений.
    
    Лимит: max_requests сообщений за time_window секунд.
    При превышении — сообщение игнорируется и записывается warning в лог.
    """

    def __init__(
        self,
        max_requests: int = 10,
        time_window: int = 60
    ) -> None:
        """
        Инициализация middleware.
        
        :param max_requests: Максимальное количество запросов в окно времени
        :param time_window: Окно времени в секундах
        """
        super().__init__()
        self.max_requests = max_requests
        self.time_window = time_window
        # Хранилище: user_id -> список временных меток
        self._requests: Dict[int, list[datetime]] = defaultdict(list)

    def _clean_old_requests(self, user_id: int) -> None:
        """Удаление старых запросов за пределами окна"""
        now = datetime.now()
        cutoff = now - timedelta(seconds=self.time_window)
        self._requests[user_id] = [
            ts for ts in self._requests[user_id]
            if ts > cutoff
        ]

    def _is_rate_limited(self, user_id: int) -> bool:
        """
        Проверка, превышен ли лимит для пользователя.
        
        :return: True если лимит превышен
        """
        self._clean_old_requests(user_id)
        return len(self._requests[user_id]) >= self.max_requests

    def _record_request(self, user_id: int) -> None:
        """Запись нового запроса"""
        self._requests[user_id].append(datetime.now())

    async def __call__(
        self,
        handler: Handler,
        event: Union[Message, CallbackQuery],
        data: Dict[str, Any]
    ) -> Any:
        """
        Обработка события.
        
        Если лимит превышен — возвращает None (событие игнорируется).
        Иначе — передаёт событие дальше.
        """
        # Получаем user_id из разных типов событий
        if isinstance(event, Message):
            user_id = event.from_user.id
        elif isinstance(event, CallbackQuery):
            user_id = event.from_user.id
        else:
            # Для других типов событий — пропускаем без ограничений
            return await handler(event, data)

        # Проверка лимита
        if self._is_rate_limited(user_id):
            logger.warning(
                f"Rate limit превышен для пользователя {user_id}. "
                f"Запросов за {self.time_window}с: {len(self._requests[user_id])}"
            )
            return None  # Игнорируем событие

        # Записываем запрос и передаём дальше
        self._record_request(user_id)
        return await handler(event, data)
