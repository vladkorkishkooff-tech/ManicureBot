# PostgreSQL Setup

Практичный путь подключения PostgreSQL к проекту без лишней боли.

## Что уже сделано в коде

- Runtime больше не создаёт таблицы через `create_all`.
- Схема должна подниматься через Alembic-миграции.
- Добавлен скрипт [run_migrations.py](/D:/Bot_manicure (Qwen2)/run_migrations.py) для подготовки БД.
- Конфиг поддерживает пул соединений для PostgreSQL.

## Самый простой маршрут

1. Создать PostgreSQL-базу.
2. Прописать `DATABASE_URL` в `.env`.
3. Установить зависимости из `requirements.txt`.
4. Выполнить:

```bash
python run_migrations.py prepare
```

5. Запустить проект:

```bash
python run_bot.py
```

## Пример `DATABASE_URL`

```env
DATABASE_URL=postgresql+psycopg://postgres:password@localhost:5432/manicure_salon
```

## Если использовать Supabase или Neon

- Создаёшь проект.
- Берёшь строку подключения PostgreSQL.
- Подставляешь её в `DATABASE_URL`.
- Выполняешь `python run_migrations.py prepare`.

Важно:
- лучше использовать обычное PostgreSQL-подключение, не завязывая код на платформенные SDK;
- GUI можно открыть через встроенную панель сервиса или через DBeaver.

## Полезные команды

```bash
python run_migrations.py prepare
python run_migrations.py upgrade
python run_migrations.py seed
python run_migrations.py check
```

## Переменные окружения

```env
RUN_DB_MIGRATIONS_ON_START=false
DB_POOL_SIZE=5
DB_MAX_OVERFLOW=10
DB_POOL_TIMEOUT_SECONDS=30
DB_POOL_RECYCLE_SECONDS=1800
```

## Практичная рекомендация

- Для быстрого старта: Supabase или Neon.
- Для удобной работы с таблицами: DBeaver.
- Для первого перехода лучше не усложнять Docker Compose и локальный self-hosted PostgreSQL, если задача сейчас быстрее стабилизировать приложение.
