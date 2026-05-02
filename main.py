"""
Основной модуль запуска бота.
Координирует инициализацию всех компонентов.
"""
import asyncio
import threading
import logging
import os
from logging.handlers import TimedRotatingFileHandler
from datetime import datetime
from zoneinfo import ZoneInfo

from uvicorn import Config, Server

from config import APP_TIMEZONE, RUN_DB_MIGRATIONS_ON_START
from database import init_db
from admin_panel import app as admin_app
from bot_init import dp, bot
from bot import configure_bot_commands, register_handlers
from runtime_context import set_notification_service
from services.notification_service import NotificationService


# Создаём директорию для логов
os.makedirs("logs", exist_ok=True)

# Настраиваем логирование
logger = logging.getLogger(__name__)
tz = ZoneInfo(APP_TIMEZONE)

# Формат логов
formatter = logging.Formatter(
    fmt='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S'
)

# Консольный обработчик
console_handler = logging.StreamHandler()
console_handler.setLevel(logging.INFO)
console_handler.setFormatter(formatter)

# Файловый обработчик с ротацией по дням
file_handler = TimedRotatingFileHandler(
    filename="logs/bot.log",
    when="D",
    interval=1,
    backupCount=30,  # Хранить 30 дней
    encoding="utf-8",
    delay=False
)
file_handler.setLevel(logging.DEBUG)
file_handler.setFormatter(formatter)

# Базовая конфигурация с двумя обработчиками
logging.basicConfig(
    level=logging.INFO,
    handlers=[console_handler, file_handler]
)


from scheduler import scheduler


def run_admin_server() -> None:
    """Запуск админ-панели в отдельном потоке"""
    config_uvicorn = Config(
        app=admin_app,
        host="0.0.0.0",
        port=8000,
        log_level="warning"
    )
    server = Server(config_uvicorn)
    try:
        logger.info("Запуск админ-панели на порту 8000...")
        server.run()
    except KeyboardInterrupt:
        logger.info("Получен сигнал остановки админ-панели")
    except Exception as e:
        logger.error(f"Ошибка админ-панели: {e}")
    finally:
        # Graceful shutdown: ждём завершения запросов (до 10 сек)
        logger.info("Остановка админ-панели...")
        server.should_exit = True


async def main() -> None:
    """Основная точка входа"""
    logger.info("=" * 50)
    logger.info("Запуск бота маникюрного салона")
    logger.info("=" * 50)

    try:
        # 1. Инициализация базы данных
        logger.info("Инициализация базы данных...")
        init_db(auto_migrate=RUN_DB_MIGRATIONS_ON_START)
        logger.info("✓ База данных инициализирована")

        # 2. Явная регистрация aiogram-router'ов
        register_handlers(dp)
        logger.info("✓ Router бота зарегистрирован")

        await configure_bot_commands()
        logger.info("✓ Команды бота настроены")

        # 3. Инициализация сервиса уведомлений
        notification_service = NotificationService(bot=bot)
        set_notification_service(notification_service)
        logger.info("✓ Сервис уведомлений инициализирован")

        # 4. Прокси настроен через переменную окружения TELEGRAM_PROXY_URL
        # GoodByeDPI должен быть запущен отдельно

        # 5. Инициализация планировщика
        scheduler.init()
        scheduler.start()
        logger.info("✓ Планировщик запущен")

        # 6. Запуск админ-панели в отдельном потоке
        admin_thread = threading.Thread(target=run_admin_server, daemon=True)
        admin_thread.start()
        logger.info("✓ Админ-панель запущена в фоновом режиме")

        # Даём время на старт сервера
        await asyncio.sleep(1)

        logger.info("=" * 50)
        logger.info("🤖 Бот готов к работе!")
        logger.info("Админ-панель: http://localhost:8000")
        logger.info(f"Время запуска: {datetime.now(tz).strftime('%Y-%m-%d %H:%M:%S %Z')}")
        logger.info("=" * 50)

        # 5. Запуск поллинга
        await dp.start_polling(bot)

    except KeyboardInterrupt:
        logger.info("Получен сигнал остановки (Ctrl+C)")
    except Exception as e:
        logger.error(f"Критическая ошибка: {e}", exc_info=True)
        raise
    finally:
        # Очистка ресурсов
        logger.info("Остановка бота...")
        scheduler.shutdown()
        set_notification_service(None)
        await bot.session.close()
        logger.info("Бот остановлен")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logger.info("Программа остановлена пользователем")
