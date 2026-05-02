"""
Скрипт запуска Telegram-бота для маникюрного салона.
Проверяет конфигурацию и запускает основное приложение.
"""
import asyncio
import logging
from pathlib import Path


logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S'
)
logger = logging.getLogger(__name__)


def check_env() -> bool:
    """
    Проверка наличия и корректности .env файла.
    Возвращает True при успешной проверке.
    """
    env_path = Path(".env")
    if not env_path.exists():
        logger.error("Файл .env не найден. Используйте .env.example как шаблон.")
        return False

    try:
        import config  # валидация конфигурации на импорте
    except ValueError as e:
        logger.error(f"Ошибка конфигурации: {e}")
        return False

    logger.info("Конфигурация найдена")
    return True


def main() -> None:
    """Точка входа для запуска бота"""
    logger.info("=" * 50)
    logger.info("Запуск бота маникюрного салона")
    logger.info("=" * 50)

    if not check_env():
        logger.error("Конфигурация не найдена или некорректна")
        return

    logger.info("Загрузка модулей...")

    try:
        from main import main as app_main
        logger.info("Запуск основного цикла...")
        asyncio.run(app_main())
    except KeyboardInterrupt:
        logger.info("Остановлено пользователем (Ctrl+C)")
    except Exception as e:
        logger.error(f"Критическая ошибка: {e}", exc_info=True)


if __name__ == "__main__":
    main()
