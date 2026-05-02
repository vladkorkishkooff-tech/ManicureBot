"""
Модуль инициализации бота и диспетчера.
Вынесен отдельно для устранения циклического импорта.
"""
import logging
from aiogram import Bot, Dispatcher
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.client.session.aiohttp import AiohttpSession
import config

from middlewares.rate_limit import RateLimitMiddleware

logger = logging.getLogger(__name__)

# Создаём сессию с увеличенными таймаутами.
# Если TELEGRAM_PROXY_URL указан, весь трафик Telegram пойдёт через прокси.
session = AiohttpSession(
    proxy=config.TELEGRAM_PROXY_URL,
    timeout=float(config.TELEGRAM_REQUEST_TIMEOUT_SECONDS),
)

bot = Bot(token=config.TELEGRAM_BOT_TOKEN, session=session)
dp = Dispatcher(storage=MemoryStorage())

if config.TELEGRAM_PROXY_URL:
    logger.info("Telegram bot will use proxy from TELEGRAM_PROXY_URL")

# Регистрация middleware
# Лимит: 10 сообщений в минуту на пользователя
dp.message.middleware(RateLimitMiddleware(max_requests=10, time_window=60))
dp.callback_query.middleware(RateLimitMiddleware(max_requests=10, time_window=60))
