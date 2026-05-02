"""
Запуск только админ-панели (без бота).
Используйте для тестирования админки.
"""
import uvicorn

from admin_panel import app
from config import RUN_DB_MIGRATIONS_ON_START
from database import init_db


if __name__ == "__main__":
    print("=" * 50)
    print("Запуск админ-панели...")
    print("Админ-панель: http://localhost:8000")
    print("Нажмите Ctrl+C для остановки")
    print("=" * 50)

    try:
        init_db(auto_migrate=RUN_DB_MIGRATIONS_ON_START)
        uvicorn.run(app, host="0.0.0.0", port=8000, log_level="info")
    except KeyboardInterrupt:
        print("\nАдмин-панель остановлена")
