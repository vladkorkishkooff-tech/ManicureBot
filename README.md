# Telegram-бот для записи в салон красоты

Pet-проект Telegram-бота для записи клиентов в маникюрный салон с админ-панелью, календарём, отзывами, напоминаниями и миграциями базы данных.

## Демо

https://github.com/user-attachments/assets/606b4ea7-4ebf-449b-af3e-544cfb1f161e

### Админ-панель

| Главная | Календарь |
|---|---|
| ![Главная](portfolio/Главная.png) | ![Календарь записей](portfolio/Календарь_Записей.png) |

| Записи | Услуги |
|---|---|
| ![Записи](portfolio/Записи.png) | ![Услуги](portfolio/Услуги.png) |

| Мастера | Отзывы |
|---|---|
| ![Мастера](portfolio/Мастера.png) | ![Отзывы](portfolio/Отзывы.png) |

## Что умеет проект

**Telegram-бот**
- Постоянное пользовательское меню после `/start`
- Выбор услуги, мастера, даты и времени
- Валидация имени клиента и номера телефона
- Подтверждение записи
- Список будущих записей
- Отмена и перенос записи
- Напоминания о визите
- Запрос отзыва после посещения

**Админ-панель**
- Дашборд с ближайшими записями
- Список записей с live-обновлением
- Календарный вид
- Управление мастерами и услугами
- Отзывы и статистика рейтингов
- API endpoints для интеграций

**Инженерные детали**
- Сервисный слой для логики записей, уведомлений и отзывов
- SQLAlchemy-модели и Alembic-миграции
- Soft-disable для мастеров и услуг с сохранением истории
- Защита активных слотов от двойного бронирования
- SQLite для локального демо, конфигурация готова к PostgreSQL
- Покрытие тестами ключевых сервисов и API админ-панели

## Технологический стек

- **Python**
- **aiogram 3** — Telegram-бот
- **FastAPI** — админ-панель и API
- **SQLAlchemy 2** — ORM
- **Alembic** — миграции базы данных
- **APScheduler** — напоминания и запросы отзывов
- **Jinja2 + Bootstrap** — интерфейс админ-панели
- **SQLite / PostgreSQL** — база данных
- **pytest** — тесты

## Архитектура

```mermaid
flowchart LR
    U["Клиент в Telegram"] --> B["aiogram Bot"]
    B --> S["Сервисный слой"]
    A["FastAPI админ-панель"] --> S
    S --> DB[("SQLite / PostgreSQL")]
    SCH["APScheduler"] --> S
    SCH --> B
```

## Структура проекта

```text
Bot_manicure/
├── bot.py                       # Обработчики Telegram-бота
├── bot_init.py                  # Инициализация бота и диспетчера
├── admin_panel.py               # FastAPI админ-панель
├── database.py                  # SQLAlchemy-модели и bootstrap БД
├── scheduler.py                 # Планировщик напоминаний и отзывов
├── services/
│   ├── appointment_service.py   # Логика записей
│   ├── notification_service.py  # Telegram-уведомления
│   ├── review_service.py        # Отзывы
│   └── validation.py            # Валидация данных клиента
├── templates/                   # Шаблоны админ-панели
├── static/                      # Статические файлы
├── alembic/                     # Миграции базы данных
├── tests/                       # Тесты
└── portfolio/                   # Демо-медиа для GitHub
```

## Быстрый старт

### 1. Установить зависимости

```bash
pip install -r requirements.txt
```

### 2. Настроить окружение

Скопируйте `.env.example` в `.env` и заполните обязательные значения:

```env
TELEGRAM_BOT_TOKEN=your_bot_token
ADMIN_USERNAME=admin
ADMIN_PASSWORD=your_admin_password
DATABASE_URL=sqlite:///./manicure_salon.db
APP_TIMEZONE=Europe/Moscow
SECRET_KEY=your_session_secret
WORK_START_HOUR=9
WORK_END_HOUR=20
SLOT_DURATION_MINUTES=30
REMINDER_HOURS_BEFORE=24,2
```

### 3. Подготовить базу данных

```bash
python run_migrations.py prepare
```

### 4. Запустить проект

```bash
python run_bot.py
```

Админ-панель: `http://localhost:8000`

## База данных

По умолчанию проект использует локальный SQLite-файл `manicure_salon.db`.

Удобные способы посмотреть базу:
- DB Browser for SQLite
- SQLite-подключение в DBeaver / DataGrip
- `sqlite3` CLI:

```bash
sqlite3 manicure_salon.db
.tables
SELECT * FROM appointments;
SELECT * FROM masters;
SELECT * FROM services;
SELECT * FROM master_services;
```

Для PostgreSQL:

```env
DATABASE_URL=postgresql+psycopg://user:password@host:5432/dbname
```

После этого примените миграции:

```bash
alembic upgrade head
```

## Тесты

```bash
pytest -q
```

Текущее проверенное состояние:

```text
76 passed
```

## Production notes

Это портфолио-MVP, а не полностью защищённый SaaS-продукт. Для реального production-использования:

- Используйте PostgreSQL вместо SQLite.
- Запускайте Alembic-миграции перед деплоем.
- Размещайте админ-панель за HTTPS и reverse proxy.
- Включите `ADMIN_SESSION_HTTPS_ONLY=true`.
- Храните секреты вне репозитория.
- Настройте регулярные бэкапы базы данных.
- Запускайте только один экземпляр scheduler, чтобы избежать дублирующихся напоминаний.
- Рассмотрите webhook-режим вместо polling для Telegram.
- Замените `MemoryStorage` на постоянное FSM-хранилище, если незавершённые пользовательские сценарии должны переживать рестарты.
- Добавьте CSRF-защиту и rate limiting для входа в админ-панель.

## Фокус для портфолио

Проект демонстрирует:

- UX Telegram-бота и stateful-сценарий записи
- Проектирование backend service layer
- CRUD админ-панели и календарный интерфейс
- Моделирование базы данных с миграциями
- Защиту от конфликтов записей
- Автоматические напоминания и отзывы
- Практическое тестирование бизнес-логики и API endpoints

## Лицензия

MIT
