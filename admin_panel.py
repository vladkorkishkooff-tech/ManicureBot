"""
Админ-панель на FastAPI.
Управление мастерами, услугами и записями.
"""
from fastapi import FastAPI, Depends, HTTPException, Form, Request, Query
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware
from sqlalchemy.orm import Session
from sqlalchemy import func
from pydantic import BaseModel
from datetime import date as date_cls, datetime, timedelta
from typing import Optional, Any, List, Dict
import os
import logging
from zoneinfo import ZoneInfo

from database import SessionLocal, Master, Appointment, Service, Review, MasterService
from config import (
    ADMIN_USERNAME,
    ADMIN_PASSWORD,
    SECRET_KEY,
    APP_TIMEZONE,
    ADMIN_SESSION_HTTPS_ONLY,
    ADMIN_SESSION_MAX_AGE_SECONDS,
)
from services.appointment_service import AppointmentService
from services.review_service import ReviewService


logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = FastAPI(title="Admin Panel")

# Настройка SessionMiddleware с безопасными параметрами
app.add_middleware(
    SessionMiddleware,
    secret_key=SECRET_KEY,
    session_cookie="admin_session",
    max_age=ADMIN_SESSION_MAX_AGE_SECONDS,
    path="/",
    same_site="lax",
    https_only=ADMIN_SESSION_HTTPS_ONLY
)

templates = Jinja2Templates(directory="templates")
tz = ZoneInfo(APP_TIMEZONE)

# Создаём директорию для статических файлов
os.makedirs("static", exist_ok=True)
app.mount("/static", StaticFiles(directory="static"), name="static")


def get_db() -> Session:
    """Dependency для сессии БД"""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


class MasterSchema(BaseModel):
    """Схема мастера для API"""
    name: str
    specialty: str
    is_available: bool = True


class ServiceSchema(BaseModel):
    """Схема услуги для API"""
    name: str
    description: str = ""
    base_price: float = 0
    is_active: bool = True


class AppointmentSchema(BaseModel):
    """Схема записи для API"""
    client_name: str
    client_phone: str
    appointment_date: date_cls | datetime
    duration: int = 60
    master_id: int
    service_id: int
    telegram_user_id: Optional[int] = None
    notes: str = ""


def is_authenticated(request: Request) -> bool:
    """Проверка аутентификации"""
    return request.session.get("authenticated", False)


def local_now_naive() -> datetime:
    """Текущее локальное время проекта в формате, совместимом с БД."""
    return datetime.now(tz).replace(tzinfo=None)


def parse_calendar_boundary(value: str) -> datetime:
    """Парсинг границы календаря с приведением aware-времени к APP_TIMEZONE."""
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is not None:
        return parsed.astimezone(tz).replace(tzinfo=None)
    return parsed


def create_master_service_links_for_master(db: Session, master: Master) -> None:
    """Создаёт связи нового мастера со всеми активными услугами."""
    active_services = db.query(Service).filter(Service.is_active == True).all()
    links = [
        MasterService(
            master_id=master.id,
            service_id=service.id,
            custom_price=service.base_price,
            is_available=master.is_available,
        )
        for service in active_services
    ]
    if links:
        db.add_all(links)


def create_master_service_links_for_service(db: Session, service: Service) -> None:
    """Создаёт связи новой услуги со всеми доступными мастерами."""
    available_masters = db.query(Master).filter(Master.is_available == True).all()
    links = [
        MasterService(
            master_id=master.id,
            service_id=service.id,
            custom_price=service.base_price,
            is_available=service.is_active,
        )
        for master in available_masters
    ]
    if links:
        db.add_all(links)


@app.post("/login")
async def login(
    request: Request,
    username: str = Form(...),
    password: str = Form(...)
) -> RedirectResponse:
    """Вход в админ-панель"""
    if username == ADMIN_USERNAME and password == ADMIN_PASSWORD:
        request.session["authenticated"] = True
        logger.info(f"Успешный вход администратора: {username}")
        return RedirectResponse(url="/dashboard", status_code=303)
    logger.warning(f"Неудачная попытка входа: {username}")
    raise HTTPException(status_code=401, detail="Неверные данные")


@app.get("/", response_class=HTMLResponse)
async def login_page(request: Request) -> HTMLResponse:
    """Страница входа"""
    if is_authenticated(request):
        return RedirectResponse(url="/dashboard")
    return templates.TemplateResponse("admin_login.html", {"request": request})


@app.get("/logout")
async def logout(request: Request) -> RedirectResponse:
    """Выход из админ-панели"""
    request.session.clear()
    logger.info("Администратор вышел из системы")
    return RedirectResponse(url="/")


@app.get("/dashboard", response_class=HTMLResponse)
async def dashboard(
    request: Request,
    db: Session = Depends(get_db)
) -> HTMLResponse:
    """Панель управления"""
    if not is_authenticated(request):
        return RedirectResponse(url="/")

    appointments = (
        db.query(Appointment)
        .filter(Appointment.is_cancelled == False)
        .order_by(Appointment.appointment_date)
        .limit(20)
        .all()
    )
    masters = db.query(Master).all()
    services = db.query(Service).filter(Service.is_active == True).all()

    return templates.TemplateResponse("dashboard.html", {
        "request": request,
        "appointments": appointments,
        "masters": masters,
        "services": services
    })


@app.get("/masters", response_class=HTMLResponse)
async def masters_list(
    request: Request,
    db: Session = Depends(get_db)
) -> HTMLResponse:
    """Список мастеров"""
    if not is_authenticated(request):
        return RedirectResponse(url="/")
    return templates.TemplateResponse("masters.html", {
        "request": request,
        "masters": db.query(Master).all()
    })


@app.get("/services", response_class=HTMLResponse)
async def services_list(
    request: Request,
    db: Session = Depends(get_db)
) -> HTMLResponse:
    """Список услуг"""
    if not is_authenticated(request):
        return RedirectResponse(url="/")
    return templates.TemplateResponse("services.html", {
        "request": request,
        "services": db.query(Service).all()
    })


@app.get("/appointments", response_class=HTMLResponse)
async def appointments_list(
    request: Request,
    page: int = Query(1, ge=1),
    per_page: int = Query(50, ge=10, le=200),
    db: Session = Depends(get_db)
) -> HTMLResponse:
    """Список записей с пагинацией"""
    if not is_authenticated(request):
        return RedirectResponse(url="/")

    # Получаем общее количество записей
    total = db.query(Appointment).filter(Appointment.is_cancelled == False).count()
    total_pages = (total + per_page - 1) // per_page

    # Получаем записи для текущей страницы
    offset = (page - 1) * per_page
    appointments = (
        db.query(Appointment)
        .filter(Appointment.is_cancelled == False)
        .order_by(Appointment.appointment_date.desc())
        .offset(offset)
        .limit(per_page)
        .all()
    )

    return templates.TemplateResponse("appointments.html", {
        "request": request,
        "appointments": appointments,
        "masters": db.query(Master).all(),
        "services": db.query(Service).all(),
        "page": page,
        "per_page": per_page,
        "total_pages": total_pages,
        "total": total
    })


@app.get("/calendar", response_class=HTMLResponse)
async def calendar_view(
    request: Request,
    db: Session = Depends(get_db)
) -> HTMLResponse:
    """Календарь записей"""
    if not is_authenticated(request):
        return RedirectResponse(url="/")
    return templates.TemplateResponse("calendar.html", {
        "request": request,
        "masters": db.query(Master).all()
    })


# === API endpoints для мастеров ===

@app.get("/api/masters")
def get_masters(
    request: Request,
    db: Session = Depends(get_db)
):
    """Получение списка мастеров (API)"""
    if not is_authenticated(request):
        raise HTTPException(status_code=401)
    masters = db.query(Master).all()
    return [
        {
            "id": m.id,
            "name": m.name,
            "specialty": m.specialty,
            "is_available": m.is_available
        }
        for m in masters
    ]


@app.post("/api/masters")
def create_master(
    request: Request,
    master: MasterSchema,
    db: Session = Depends(get_db)
):
    """Создание мастера (API)"""
    if not is_authenticated(request):
        raise HTTPException(status_code=401)
    db_master = Master(**master.model_dump())
    db.add(db_master)
    db.flush()
    create_master_service_links_for_master(db, db_master)
    db.commit()
    db.refresh(db_master)
    logger.info(f"Создан мастер ID={db_master.id}: {db_master.name}")
    return {
        "id": db_master.id,
        "name": db_master.name,
        "specialty": db_master.specialty,
        "is_available": db_master.is_available
    }


@app.put("/api/masters/{master_id}")
def update_master(
    request: Request,
    master_id: int,
    master: MasterSchema,
    db: Session = Depends(get_db)
):
    """Обновление мастера (API)"""
    if not is_authenticated(request):
        raise HTTPException(status_code=401)
    db_master = db.query(Master).filter(Master.id == master_id).first()
    if not db_master:
        raise HTTPException(status_code=404)
    for key, value in master.model_dump().items():
        setattr(db_master, key, value)
    if db_master.is_available:
        existing_service_ids = {
            relation.service_id
            for relation in db.query(MasterService).filter(MasterService.master_id == master_id).all()
        }
        active_services = db.query(Service).filter(Service.is_active == True).all()
        for service in active_services:
            if service.id not in existing_service_ids:
                db.add(MasterService(
                    master_id=master_id,
                    service_id=service.id,
                    custom_price=service.base_price,
                    is_available=True,
                ))
        active_service_ids = [service.id for service in active_services]
        db.query(MasterService).filter(
            MasterService.master_id == master_id,
            MasterService.service_id.in_(active_service_ids),
        ).update({"is_available": True}, synchronize_session=False)
    db.commit()
    logger.info(f"Обновлен мастер ID={master_id}")
    return {
        "id": db_master.id,
        "name": db_master.name,
        "specialty": db_master.specialty,
        "is_available": db_master.is_available
    }


@app.delete("/api/masters/{master_id}")
def delete_master(
    request: Request,
    master_id: int,
    db: Session = Depends(get_db)
) -> Dict[str, str]:
    """Удаление мастера (API)"""
    if not is_authenticated(request):
        raise HTTPException(status_code=401)
    master = db.query(Master).filter(Master.id == master_id).first()
    if not master:
        raise HTTPException(status_code=404)
    master.is_available = False
    db.query(MasterService).filter(MasterService.master_id == master_id).update(
        {"is_available": False},
        synchronize_session=False,
    )
    db.commit()
    logger.info(f"Отключен мастер ID={master_id}")
    return {"message": "Отключено"}


# === API endpoints для услуг ===

@app.get("/api/services")
def get_services(
    request: Request,
    db: Session = Depends(get_db)
):
    """Получение списка услуг (API)"""
    if not is_authenticated(request):
        raise HTTPException(status_code=401)
    services = db.query(Service).all()
    return [
        {
            "id": s.id,
            "name": s.name,
            "description": s.description,
            "base_price": float(s.base_price),
            "is_active": s.is_active
        }
        for s in services
    ]


@app.post("/api/services")
def create_service(
    request: Request,
    service: ServiceSchema,
    db: Session = Depends(get_db)
):
    """Создание услуги (API)"""
    if not is_authenticated(request):
        raise HTTPException(status_code=401)
    payload = service.model_dump()
    payload["name"] = payload["name"].strip()
    payload["description"] = payload["description"].strip()
    if not payload["name"]:
        raise HTTPException(status_code=400, detail="Название услуги не может быть пустым")
    if payload["base_price"] < 0:
        raise HTTPException(status_code=400, detail="Цена услуги не может быть отрицательной")

    db_service = Service(**payload)
    db.add(db_service)
    db.flush()
    create_master_service_links_for_service(db, db_service)
    db.commit()
    db.refresh(db_service)
    logger.info(f"Создана услуга ID={db_service.id}: {db_service.name}")
    return {
        "id": db_service.id,
        "name": db_service.name,
        "description": db_service.description,
        "base_price": float(db_service.base_price),
        "is_active": db_service.is_active
    }


@app.put("/api/services/{service_id}")
def update_service(
    request: Request,
    service_id: int,
    service: ServiceSchema,
    db: Session = Depends(get_db)
):
    """Обновление услуги (API)"""
    if not is_authenticated(request):
        raise HTTPException(status_code=401)
    db_service = db.query(Service).filter(Service.id == service_id).first()
    if not db_service:
        raise HTTPException(status_code=404)
    payload = service.model_dump()
    payload["name"] = payload["name"].strip()
    payload["description"] = payload["description"].strip()
    if not payload["name"]:
        raise HTTPException(status_code=400, detail="Название услуги не может быть пустым")
    if payload["base_price"] < 0:
        raise HTTPException(status_code=400, detail="Цена услуги не может быть отрицательной")

    for key, value in payload.items():
        setattr(db_service, key, value)
    if db_service.is_active:
        existing_master_ids = {
            relation.master_id
            for relation in db.query(MasterService).filter(MasterService.service_id == service_id).all()
        }
        available_masters = db.query(Master).filter(Master.is_available == True).all()
        for master in available_masters:
            if master.id not in existing_master_ids:
                db.add(MasterService(
                    master_id=master.id,
                    service_id=service_id,
                    custom_price=db_service.base_price,
                    is_available=True,
                ))
        available_master_ids = [master.id for master in available_masters]
        db.query(MasterService).filter(
            MasterService.service_id == service_id,
            MasterService.master_id.in_(available_master_ids),
        ).update({"is_available": True}, synchronize_session=False)
    db.commit()
    logger.info(f"Обновлена услуга ID={service_id}")
    return {
        "id": db_service.id,
        "name": db_service.name,
        "description": db_service.description,
        "base_price": float(db_service.base_price),
        "is_active": db_service.is_active
    }


@app.delete("/api/services/{service_id}")
def delete_service(
    request: Request,
    service_id: int,
    db: Session = Depends(get_db)
) -> Dict[str, str]:
    """Удаление услуги (API)"""
    if not is_authenticated(request):
        raise HTTPException(status_code=401)
    service = db.query(Service).filter(Service.id == service_id).first()
    if not service:
        raise HTTPException(status_code=404)
    service.is_active = False
    db.query(MasterService).filter(MasterService.service_id == service_id).update(
        {"is_available": False},
        synchronize_session=False,
    )
    db.commit()
    logger.info(f"Отключена услуга ID={service_id}")
    return {"message": "Отключено"}


# === API endpoints для записей ===

@app.get("/api/appointments")
def get_appointments(
    request: Request,
    page: int = Query(1, ge=1),
    per_page: int = Query(50, ge=10, le=200),
    active_only: bool = Query(True),
    sort_asc: bool = Query(False),
    db: Session = Depends(get_db)
):
    """Получение списка записей (API) с пагинацией"""
    if not is_authenticated(request):
        raise HTTPException(status_code=401)

    offset = (page - 1) * per_page
    query = db.query(Appointment)
    if active_only:
        query = query.filter(Appointment.is_cancelled == False)

    order_by_clause = Appointment.appointment_date.asc() if sort_asc else Appointment.appointment_date.desc()
    appointments = query.order_by(order_by_clause).offset(offset).limit(per_page).all()
    return [
        {
            "id": a.id,
            "client_name": a.client_name,
            "client_phone": a.client_phone,
            "appointment_date": a.appointment_date.isoformat(),
            "duration": a.duration,
            "master_id": a.master_id,
            "master_name": a.master.name if a.master else None,
            "service_id": a.service_id,
            "service_name": a.service.name if a.service else None,
            "is_confirmed": a.is_confirmed,
            "is_cancelled": a.is_cancelled
        }
        for a in appointments
    ]


@app.get("/api/appointments/upcoming")
def get_upcoming_appointments(
    request: Request,
    limit: int = Query(20, ge=1, le=100),
    master_id: Optional[int] = None,
    db: Session = Depends(get_db)
) -> List[Dict[str, Any]]:
    """Ближайшие активные записи для лайв-обновления админки."""
    if not is_authenticated(request):
        raise HTTPException(status_code=401)

    now = local_now_naive()
    query = db.query(Appointment).filter(
        Appointment.is_cancelled == False,
        Appointment.appointment_date >= now
    )
    if master_id is not None:
        query = query.filter(Appointment.master_id == master_id)

    appointments = query.order_by(Appointment.appointment_date.asc()).limit(limit).all()
    return [
        {
            "id": appointment.id,
            "client_name": appointment.client_name,
            "client_phone": appointment.client_phone,
            "appointment_date": appointment.appointment_date.isoformat(),
            "master_name": appointment.master.name if appointment.master else None,
            "service_name": appointment.service.name if appointment.service else None,
            "is_confirmed": appointment.is_confirmed,
        }
        for appointment in appointments
    ]


@app.get("/api/appointments/calendar")
def get_appointments_calendar(
    request: Request,
    start: Optional[str] = None,
    end: Optional[str] = None,
    master_id: Optional[int] = None,
    db: Session = Depends(get_db)
) -> List[Dict[str, Any]]:
    """Получение записей для календаря (API)"""
    if not is_authenticated(request):
        raise HTTPException(status_code=401)

    query = db.query(Appointment).filter(Appointment.is_cancelled == False)
    if master_id is not None:
        query = query.filter(Appointment.master_id == master_id)

    if start:
        try:
            start_date = parse_calendar_boundary(start)
            query = query.filter(Appointment.appointment_date >= start_date)
        except ValueError as e:
            logger.error(f"Неверный формат даты start: {e}")
    if end:
        try:
            end_date = parse_calendar_boundary(end)
            query = query.filter(Appointment.appointment_date <= end_date)
        except ValueError as e:
            logger.error(f"Неверный формат даты end: {e}")

    appointments = query.all()
    events: List[Dict[str, Any]] = []
    for appt in appointments:
        service_name = appt.service.name if appt.service else "Услуга"
        events.append({
            "id": appt.id,
            "title": f"{appt.client_name} - {service_name}",
            "start": appt.appointment_date.isoformat(),
            "end": (appt.appointment_date + timedelta(minutes=appt.duration)).isoformat(),
            "color": "#28a745" if appt.is_confirmed else "#ffc107",
            "extendedProps": {
                "master": appt.master.name,
                "phone": appt.client_phone,
                "service": service_name,
                "duration": appt.duration,
                "confirmed": appt.is_confirmed
            }
        })
    return events


@app.post("/api/appointments")
def create_appointment(
    request: Request,
    appointment: AppointmentSchema,
    db: Session = Depends(get_db)
):
    """Создание записи (API)"""
    if not is_authenticated(request):
        raise HTTPException(status_code=401)
    appointment_service = AppointmentService(db)
    try:
        db_appointment = appointment_service.create_appointment_for_date(
            telegram_user_id=appointment.telegram_user_id,
            client_name=appointment.client_name,
            client_phone=appointment.client_phone,
            master_id=appointment.master_id,
            service_id=appointment.service_id,
            appointment_date=appointment.appointment_date,
            duration=appointment.duration,
            notes=appointment.notes
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    logger.info(f"Создана запись ID={db_appointment.id}")
    return {
        "id": db_appointment.id,
        "client_name": db_appointment.client_name,
        "appointment_date": db_appointment.appointment_date.isoformat()
    }


@app.put("/api/appointments/{appointment_id}")
def update_appointment(
    request: Request,
    appointment_id: int,
    appointment: AppointmentSchema,
    db: Session = Depends(get_db)
):
    """Обновление записи (API)"""
    if not is_authenticated(request):
        raise HTTPException(status_code=401)
    appointment_service = AppointmentService(db)
    try:
        db_appointment = appointment_service.update_appointment_for_date(
            appointment_id=appointment_id,
            client_name=appointment.client_name,
            client_phone=appointment.client_phone,
            master_id=appointment.master_id,
            service_id=appointment.service_id,
            appointment_date=appointment.appointment_date,
            duration=appointment.duration,
            notes=appointment.notes,
            telegram_user_id=appointment.telegram_user_id
        )
    except ValueError as e:
        status_code = 404 if "не найдена" in str(e) else 400
        raise HTTPException(status_code=status_code, detail=str(e)) from e
    logger.info(f"Обновлена запись ID={appointment_id}")
    return {
        "id": db_appointment.id,
        "client_name": db_appointment.client_name,
        "appointment_date": db_appointment.appointment_date.isoformat()
    }


@app.delete("/api/appointments/{appointment_id}")
async def delete_appointment(
    request: Request,
    appointment_id: int,
    db: Session = Depends(get_db)
) -> Dict[str, str]:
    """Отмена записи (API)"""
    if not is_authenticated(request):
        raise HTTPException(status_code=401)
    appointment_service = AppointmentService(db)
    appointment = db.query(Appointment).filter(Appointment.id == appointment_id).first()
    if not appointment:
        raise HTTPException(status_code=404)

    try:
        appointment_service.cancel_appointment(
            appointment_id=appointment_id,
            is_admin=True
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e

    db.refresh(appointment)
    from runtime_context import get_notification_service
    notification_service = get_notification_service()
    if notification_service and appointment.telegram_user_id:
        await notification_service.send_cancellation_notice(appointment)

    logger.info(f"Отменена запись ID={appointment_id}")
    return {"message": "Отменено"}


# === API endpoints для отзывов ===

@app.get("/api/reviews")
def get_reviews(
    request: Request,
    limit: int = Query(100, ge=1, le=500),
    db: Session = Depends(get_db)
) -> List[Dict[str, Any]]:
    """Получение списка отзывов (API)"""
    if not is_authenticated(request):
        raise HTTPException(status_code=401)
    
    review_service = ReviewService(db)
    try:
        reviews = review_service.get_all_reviews(limit=limit)
        return [
            {
                "id": r.id,
                "appointment_id": r.appointment_id,
                "rating": r.rating,
                "comment": r.comment,
                "created_at": r.created_at.isoformat(),
                "master_name": r.appointment.master.name if r.appointment.master else None,
                "client_name": r.appointment.client_name,
                "service_name": r.appointment.service.name if r.appointment.service else None
            }
            for r in reviews
        ]
    finally:
        review_service.close()


@app.get("/api/reviews/stats")
def get_reviews_stats(
    request: Request,
    db: Session = Depends(get_db)
) -> Dict[str, Any]:
    """Получение статистики отзывов (API)"""
    if not is_authenticated(request):
        raise HTTPException(status_code=401)
    
    review_service = ReviewService(db)
    try:
        return review_service.get_rating_stats()
    finally:
        review_service.close()


@app.get("/reviews", response_class=HTMLResponse)
async def reviews_list(
    request: Request,
    db: Session = Depends(get_db)
) -> HTMLResponse:
    """Страница отзывов"""
    if not is_authenticated(request):
        return RedirectResponse(url="/")

    review_service = ReviewService(db)
    try:
        reviews = review_service.get_all_reviews(limit=100)
        stats = review_service.get_rating_stats()

        return templates.TemplateResponse("reviews.html", {
            "request": request,
            "reviews": reviews,
            "stats": stats
        })
    finally:
        review_service.close()


# === API статистики ===

@app.get("/api/stats")
def get_stats(
    request: Request,
    period: str = Query("week", pattern="^(day|week|month)$"),
    db: Session = Depends(get_db)
) -> Dict[str, Any]:
    """
    Получение статистики для дашборда.
    
    :param period: Период (day, week, month)
    """
    if not is_authenticated(request):
        raise HTTPException(status_code=401)

    # Вычисляем границы периода
    now = local_now_naive()
    if period == "day":
        start_date = now.replace(hour=0, minute=0, second=0, microsecond=0)
    elif period == "week":
        start_date = now - timedelta(days=now.weekday())
        start_date = start_date.replace(hour=0, minute=0, second=0, microsecond=0)
    else:  # month
        start_date = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)

    # Записи за период
    total_appointments = db.query(Appointment).filter(
        Appointment.appointment_date >= start_date,
        Appointment.is_cancelled == False
    ).count()

    cancelled_appointments = db.query(Appointment).filter(
        Appointment.appointment_date >= start_date,
        Appointment.is_cancelled == True
    ).count()

    # Выручка (сумма базовых цен услуг)
    revenue = db.query(func.sum(Service.base_price)).join(
        Appointment, Appointment.service_id == Service.id
    ).filter(
        Appointment.appointment_date >= start_date,
        Appointment.is_cancelled == False
    ).scalar() or 0

    # Топ мастеров по количеству записей
    top_masters = db.query(
        Master.id,
        Master.name,
        func.count(Appointment.id).label("count")
    ).join(
        Appointment, Appointment.master_id == Master.id
    ).filter(
        Appointment.appointment_date >= start_date,
        Appointment.is_cancelled == False
    ).group_by(
        Master.id, Master.name
    ).order_by(
        func.count(Appointment.id).desc()
    ).limit(5).all()

    # Топ услуг
    top_services = db.query(
        Service.id,
        Service.name,
        func.count(Appointment.id).label("count")
    ).join(
        Appointment, Appointment.service_id == Service.id
    ).filter(
        Appointment.appointment_date >= start_date,
        Appointment.is_cancelled == False
    ).group_by(
        Service.id, Service.name
    ).order_by(
        func.count(Appointment.id).desc()
    ).limit(5).all()

    return {
        "period": period,
        "total_appointments": total_appointments,
        "cancelled_appointments": cancelled_appointments,
        "revenue": float(revenue),
        "top_masters": [
            {"id": m.id, "name": m.name, "count": m.count}
            for m in top_masters
        ],
        "top_services": [
            {"id": s.id, "name": s.name, "count": s.count}
            for s in top_services
        ]
    }
