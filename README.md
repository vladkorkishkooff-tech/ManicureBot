# Telegram Booking Bot for Beauty Salon

Pet-проект Telegram-бота для записи клиентов в маникюрный салон с админ-панелью, календарём, отзывами, напоминаниями и миграциями базы данных.

## Demo

<video src="portfolio/VideoGit.mp4" controls width="100%"></video>

[Открыть видео отдельно](portfolio/VideoGit.mp4)

### Admin Panel

| Главная | Календарь |
|---|---|
| ![Главная](portfolio/Главная.png) | ![Календарь записей](portfolio/Календарь_Записей.png) |

| Записи | Услуги |
|---|---|
| ![Записи](portfolio/Записи.png) | ![Услуги](portfolio/Услуги.png) |

| Мастера | Отзывы |
|---|---|
| ![Мастера](portfolio/Мастера.png) | ![Отзывы](portfolio/Отзывы.png) |

## What It Does

**Telegram bot**
- Persistent user menu after `/start`
- Service, master, date and time selection
- Client name and phone validation
- Booking confirmation
- Future appointment list
- Appointment cancellation and rescheduling
- Visit reminders
- Review request after appointment

**Admin panel**
- Dashboard with upcoming appointments
- Appointment list with live refresh
- Calendar view
- Master and service management
- Reviews and rating stats
- API endpoints for integrations

**Engineering details**
- Service layer for appointment, notification and review logic
- SQLAlchemy models and Alembic migrations
- Soft-disable for masters/services to preserve history
- Unique active-slot protection against double booking
- SQLite for local demo, PostgreSQL-ready configuration
- Pytest coverage for core services and admin API

## Tech Stack

- **Python**
- **aiogram 3** — Telegram bot
- **FastAPI** — admin panel and API
- **SQLAlchemy 2** — ORM
- **Alembic** — database migrations
- **APScheduler** — reminders and review requests
- **Jinja2 + Bootstrap** — admin UI
- **SQLite / PostgreSQL** — database
- **pytest** — tests

## Architecture

```mermaid
flowchart LR
    U["Client in Telegram"] --> B["aiogram Bot"]
    B --> S["Service Layer"]
    A["FastAPI Admin Panel"] --> S
    S --> DB[("SQLite / PostgreSQL")]
    SCH["APScheduler"] --> S
    SCH --> B
```

## Project Structure

```text
Bot_manicure/
├── bot.py                       # Telegram bot handlers
├── bot_init.py                  # Bot and dispatcher initialization
├── admin_panel.py               # FastAPI admin panel
├── database.py                  # SQLAlchemy models and DB bootstrap
├── scheduler.py                 # Reminders and review scheduler
├── services/
│   ├── appointment_service.py   # Booking logic
│   ├── notification_service.py  # Telegram notifications
│   ├── review_service.py        # Reviews
│   └── validation.py            # Client data validation
├── templates/                   # Admin panel templates
├── static/                      # Static assets
├── alembic/                     # Database migrations
├── tests/                       # Tests
└── portfolio/                   # Demo media for GitHub
```

## Quick Start

### 1. Install dependencies

```bash
pip install -r requirements.txt
```

### 2. Configure environment

Copy `.env.example` to `.env` and fill required values:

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

### 3. Prepare database

```bash
python run_migrations.py prepare
```

### 4. Run

```bash
python run_bot.py
```

Admin panel: `http://localhost:8000`

## Database

By default, the project uses local SQLite file `manicure_salon.db`.

Useful ways to inspect it:
- DB Browser for SQLite
- DBeaver / DataGrip SQLite connection
- `sqlite3` CLI:

```bash
sqlite3 manicure_salon.db
.tables
SELECT * FROM appointments;
SELECT * FROM masters;
SELECT * FROM services;
SELECT * FROM master_services;
```

For PostgreSQL:

```env
DATABASE_URL=postgresql+psycopg://user:password@host:5432/dbname
```

Then apply migrations:

```bash
alembic upgrade head
```

## Tests

```bash
pytest -q
```

Current checked state:

```text
76 passed
```

## Production Notes

This is a portfolio MVP, not a hardened SaaS product. For real production usage:

- Use PostgreSQL instead of SQLite.
- Run Alembic migrations before deployment.
- Put the admin panel behind HTTPS and a reverse proxy.
- Enable `ADMIN_SESSION_HTTPS_ONLY=true`.
- Store secrets outside the repository.
- Configure regular database backups.
- Run only one scheduler instance to avoid duplicated reminders.
- Consider webhook mode instead of polling for Telegram.
- Replace `MemoryStorage` with persistent FSM storage if unfinished user flows must survive restarts.
- Add CSRF protection and login rate limiting for the admin panel.

## Portfolio Focus

This project demonstrates:

- Telegram bot UX and stateful booking flow
- Backend service-layer design
- Admin CRUD and calendar interface
- Database modeling with migrations
- Appointment conflict prevention
- Automated reminders and reviews
- Practical testing of business logic and API endpoints

## License

MIT
