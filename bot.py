"""
Telegram-бот для маникюрного салона.
Обработчики команд и запись клиентов.
"""
from datetime import datetime, timedelta
import logging
from pathlib import Path
from typing import List

from aiogram import Dispatcher, F, Router, types
from aiogram.exceptions import TelegramAPIError, TelegramNetworkError
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    BotCommand,
    FSInputFile,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
)

from bot_init import bot
from database import Appointment, Master, Service, SessionLocal
from services.appointment_service import AppointmentService
from services.review_service import ReviewService
from services.validation import validate_name, validate_phone


logger = logging.getLogger(__name__)
router = Router(name="salon_bot")
_handlers_registered = False

# Техническая длительность слота для проверки занятости мастера.
# Пользователю мы ее не показываем.
DEFAULT_BOOKING_DURATION_MINUTES = 60
PRICE_IMAGE_PATH = Path(__file__).resolve().parent / "images" / "Price.jpg"


def register_handlers(dispatcher: Dispatcher) -> None:
    """Явная регистрация router в dispatcher."""
    global _handlers_registered
    if _handlers_registered:
        return
    dispatcher.include_router(router)
    _handlers_registered = True


async def configure_bot_commands() -> None:
    """Настройка бокового меню команд Telegram."""
    try:
        await bot.set_my_commands([
            BotCommand(command="start", description="Открыть меню"),
        ])
    except (TelegramNetworkError, TelegramAPIError) as error:
        logger.warning("Не удалось обновить команды бота в Telegram: %s", error)


class BookingState(StatesGroup):
    """Состояния процесса записи."""

    select_service = State()
    select_master = State()
    select_date = State()
    select_time = State()
    enter_name = State()
    enter_phone = State()
    confirm = State()


class RescheduleState(StatesGroup):
    """Состояния процесса переноса записи."""

    select_appointment = State()
    select_date = State()
    select_time = State()
    confirm = State()


class ReviewState(StatesGroup):
    """Состояния процесса оставления отзыва."""

    enter_comment = State()


def build_grid_keyboard(
    buttons: List[InlineKeyboardButton],
    columns: int,
) -> InlineKeyboardMarkup:
    """Построение компактной inline-клавиатуры в виде сетки."""
    rows = [
        buttons[index:index + columns]
        for index in range(0, len(buttons), columns)
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)


def format_price(value: object) -> str:
    """Форматирование цены без лишних нулей после запятой."""
    numeric_value = float(value)
    if numeric_value.is_integer():
        return str(int(numeric_value))
    return f"{numeric_value:.2f}".rstrip("0").rstrip(".")


def format_service_button_text(service: Service) -> str:
    """Единый компактный формат кнопки услуги."""
    return f"{service.name} - {format_price(service.base_price)} р."


def get_main_keyboard() -> InlineKeyboardMarkup:
    """Главное меню бота."""
    buttons = [
        InlineKeyboardButton(text="Записаться", callback_data="book_appointment"),
        InlineKeyboardButton(text="Мои записи", callback_data="my_appointments"),
        InlineKeyboardButton(text="Отменить запись", callback_data="cancel_appointment"),
        InlineKeyboardButton(text="Перенести запись", callback_data="reschedule_appointment"),
    ]
    return build_grid_keyboard(buttons, columns=2)


def get_persistent_menu_keyboard() -> ReplyKeyboardMarkup:
    """Постоянное меню под полем ввода Telegram."""
    return ReplyKeyboardMarkup(
        keyboard=[
            [
                KeyboardButton(text="Записаться"),
                KeyboardButton(text="Мои записи"),
            ],
            [
                KeyboardButton(text="Отменить запись"),
                KeyboardButton(text="Перенести запись"),
            ],
        ],
        resize_keyboard=True,
        input_field_placeholder="Выберите действие",
    )


async def send_main_menu(user_id: int, text: str = "Выберите действие:") -> None:
    """Отправить постоянное меню и inline-меню для совместимости со старым UX."""
    await bot.send_message(
        user_id,
        text,
        reply_markup=get_persistent_menu_keyboard(),
    )
    await bot.send_message(
        user_id,
        "Быстрые действия:",
        reply_markup=get_main_keyboard(),
    )


def get_services_keyboard(services: List[Service]) -> InlineKeyboardMarkup:
    """Клавиатура с услугами."""
    buttons = [
        InlineKeyboardButton(
            text=format_service_button_text(service),
            callback_data=f"select_service_{service.id}",
        )
        for service in services
    ]
    return build_grid_keyboard(buttons, columns=1)


async def send_services_prompt(user_id: int, services: List[Service]) -> None:
    """Отправка выбора услуги с fallback, если Telegram рвёт загрузку картинки."""
    keyboard = get_services_keyboard(services)
    if PRICE_IMAGE_PATH.exists():
        try:
            await bot.send_photo(
                user_id,
                photo=FSInputFile(str(PRICE_IMAGE_PATH)),
                caption="Выберите услугу:",
                reply_markup=keyboard,
            )
            return
        except (TelegramNetworkError, TelegramAPIError) as error:
            logger.warning(
                "Не удалось отправить прайс-картинку, отправляем текстовый выбор услуг: %s",
                error,
            )

    await bot.send_message(
        user_id,
        "Выберите услугу:",
        reply_markup=keyboard,
    )


def get_masters_keyboard(masters: List[Master]) -> InlineKeyboardMarkup:
    """Клавиатура с мастерами."""
    buttons = [
        InlineKeyboardButton(text=master.name, callback_data=f"select_master_{master.id}")
        for master in masters
    ]
    return build_grid_keyboard(buttons, columns=2)


def get_dates_keyboard(days_count: int = 30, prefix: str = "select_date") -> InlineKeyboardMarkup:
    """Клавиатура с датами на ближайшие days_count дней."""
    today = datetime.now()
    buttons = [
        InlineKeyboardButton(
            text=(today + timedelta(days=index)).strftime("%d.%m"),
            callback_data=f"{prefix}_{(today + timedelta(days=index)).strftime('%Y-%m-%d')}",
        )
        for index in range(days_count)
    ]
    return build_grid_keyboard(buttons, columns=4)


def get_time_slots_keyboard(slots: List[datetime], prefix: str) -> InlineKeyboardMarkup:
    """Клавиатура с доступными временными слотами."""
    buttons = [
        InlineKeyboardButton(
            text=slot.strftime("%H:%M"),
            callback_data=f"{prefix}_{slot.strftime('%H:%M')}",
        )
        for slot in slots
    ]
    return build_grid_keyboard(buttons, columns=3)


def get_confirm_keyboard() -> InlineKeyboardMarkup:
    """Клавиатура подтверждения записи."""
    buttons = [
        InlineKeyboardButton(text="Подтвердить", callback_data="confirm_booking"),
        InlineKeyboardButton(text="Отмена", callback_data="cancel_booking"),
    ]
    return build_grid_keyboard(buttons, columns=2)


def get_reschedule_confirm_keyboard() -> InlineKeyboardMarkup:
    """Клавиатура подтверждения переноса."""
    buttons = [
        InlineKeyboardButton(text="Подтвердить", callback_data="confirm_reschedule"),
        InlineKeyboardButton(text="Отмена", callback_data="cancel_reschedule"),
    ]
    return build_grid_keyboard(buttons, columns=2)


def get_appointments_keyboard(appointments: List[Appointment], prefix: str) -> InlineKeyboardMarkup:
    """Клавиатура со списком записей пользователя."""
    buttons = [
        InlineKeyboardButton(
            text=f"{appointment.appointment_date.strftime('%d.%m %H:%M')} - "
            f"{appointment.service.name if appointment.service else 'Услуга'}",
            callback_data=f"{prefix}{appointment.id}",
        )
        for appointment in appointments
    ]
    return build_grid_keyboard(buttons, columns=1)


def parse_state_datetime(value: str) -> datetime:
    """Парсинг datetime, сохраненного в состоянии FSM."""
    return datetime.fromisoformat(value)


def build_datetime(date_str: str, time_str: str) -> datetime:
    """Сборка datetime из выбранных даты и времени."""
    return datetime.strptime(f"{date_str} {time_str}", "%Y-%m-%d %H:%M")


async def show_booking_slots(user_id: int, state: FSMContext) -> bool:
    """Показать пользователю доступные времена для выбранной даты."""
    data = await state.get_data()
    selected_date = datetime.strptime(data["selected_date"], "%Y-%m-%d")

    appointment_service = AppointmentService()
    try:
        slots = appointment_service.get_available_slots(
            master_id=data["master_id"],
            date=selected_date,
            service_duration=DEFAULT_BOOKING_DURATION_MINUTES,
        )
    finally:
        appointment_service.close()

    if not slots:
        await state.set_state(BookingState.select_date)
        await bot.send_message(
            user_id,
            "На выбранную дату нет свободного времени. Выберите другую дату:",
            reply_markup=get_dates_keyboard(),
        )
        return False

    await state.set_state(BookingState.select_time)
    await bot.send_message(
        user_id,
        "Выберите удобное время:",
        reply_markup=get_time_slots_keyboard(slots, "booking_time"),
    )
    return True


async def show_reschedule_slots(user_id: int, state: FSMContext) -> bool:
    """Показать пользователю доступные времена для переноса записи."""
    data = await state.get_data()
    selected_date = datetime.strptime(data["new_date"], "%Y-%m-%d")

    appointment_service = AppointmentService()
    try:
        slots = appointment_service.get_available_slots(
            master_id=data["reschedule_master_id"],
            date=selected_date,
            service_duration=DEFAULT_BOOKING_DURATION_MINUTES,
            exclude_appointment_id=data["reschedule_appointment_id"],
        )
    finally:
        appointment_service.close()

    if not slots:
        await state.set_state(RescheduleState.select_date)
        await bot.send_message(
            user_id,
            "На выбранную дату нет свободного времени. Выберите другую дату:",
            reply_markup=get_dates_keyboard(),
        )
        return False

    await state.set_state(RescheduleState.select_time)
    await bot.send_message(
        user_id,
        "Выберите новое время:",
        reply_markup=get_time_slots_keyboard(slots, "reschedule_time"),
    )
    return True


async def start_booking_flow(user_id: int, state: FSMContext) -> None:
    """Начать сценарий записи из inline или постоянного меню."""
    await state.clear()
    db = SessionLocal()
    try:
        services = db.query(Service).filter(Service.is_active == True).all()
        if not services:
            await bot.send_message(user_id, "Нет доступных услуг.")
            return

        await state.set_state(BookingState.select_service)
        await send_services_prompt(user_id, services)
    finally:
        db.close()


async def show_client_appointments(user_id: int) -> None:
    """Показать будущие активные записи клиента."""
    appointment_service = AppointmentService()
    try:
        appointments = appointment_service.get_client_appointments(user_id)
        if not appointments:
            await bot.send_message(
                user_id,
                "Нет будущих активных записей.",
            )
            return

        text = "Ваши будущие записи:\n\n"
        for appointment in appointments:
            status = "✓" if appointment.is_confirmed else "○"
            text += f"{status} {appointment.appointment_date.strftime('%d.%m.%Y %H:%M')}\n"
            text += f"  Мастер: {appointment.master.name}\n"
            text += f"  Услуга: {appointment.service.name if appointment.service else 'Не указана'}\n\n"

        await bot.send_message(user_id, text)
    finally:
        appointment_service.close()


async def show_cancel_menu(user_id: int) -> None:
    """Показать меню отмены будущих записей."""
    appointment_service = AppointmentService()
    try:
        appointments = appointment_service.get_client_appointments(user_id)
        if not appointments:
            await bot.send_message(user_id, "Нет будущих записей для отмены.")
            return

        await bot.send_message(
            user_id,
            "Выберите запись для отмены:",
            reply_markup=get_appointments_keyboard(appointments, "cancel_appt_"),
        )
    finally:
        appointment_service.close()


async def show_reschedule_menu(user_id: int, state: FSMContext) -> None:
    """Показать меню переноса будущих записей."""
    await state.clear()
    appointment_service = AppointmentService()
    try:
        appointments = appointment_service.get_client_appointments(user_id)
        if not appointments:
            await bot.send_message(user_id, "Нет будущих записей для переноса.")
            return

        await state.set_state(RescheduleState.select_appointment)
        await bot.send_message(
            user_id,
            "Выберите запись для переноса:",
            reply_markup=get_appointments_keyboard(appointments, "reschedule_appt_"),
        )
    finally:
        appointment_service.close()


@router.message(Command("start"))
async def cmd_start(message: types.Message, state: FSMContext) -> None:
    """Обработчик команды /start."""
    await state.clear()
    await message.answer(
        "Привет! Я бот для записи в маникюрный салон.\n\nВыберите действие:",
        reply_markup=get_persistent_menu_keyboard(),
    )
    await message.answer("Быстрые действия:", reply_markup=get_main_keyboard())


@router.message(F.text == "Записаться")
async def process_book_appointment_text(message: types.Message, state: FSMContext) -> None:
    """Запуск записи из постоянного меню."""
    await start_booking_flow(message.from_user.id, state)


@router.message(F.text == "Мои записи")
async def process_my_appointments_text(message: types.Message, state: FSMContext) -> None:
    """Просмотр записей из постоянного меню."""
    await state.clear()
    await show_client_appointments(message.from_user.id)


@router.message(F.text == "Отменить запись")
async def process_cancel_appointment_menu_text(message: types.Message, state: FSMContext) -> None:
    """Меню отмены из постоянного меню."""
    await state.clear()
    await show_cancel_menu(message.from_user.id)


@router.message(F.text == "Перенести запись")
async def process_reschedule_menu_text(message: types.Message, state: FSMContext) -> None:
    """Меню переноса из постоянного меню."""
    await show_reschedule_menu(message.from_user.id, state)


@router.callback_query(F.data == "book_appointment")
async def process_book_appointment(callback_query: types.CallbackQuery, state: FSMContext) -> None:
    """Начало процесса записи."""
    await callback_query.answer()
    await start_booking_flow(callback_query.from_user.id, state)


@router.callback_query(F.data.startswith("select_service_"), BookingState.select_service)
async def process_select_service(callback_query: types.CallbackQuery, state: FSMContext) -> None:
    """Выбор услуги."""
    await callback_query.answer()
    service_id = int(callback_query.data.split("_")[2])
    await state.update_data(service_id=service_id)

    appointment_service = AppointmentService()
    try:
        masters = appointment_service.get_available_masters_for_service(service_id)
        if not masters:
            await bot.send_message(
                callback_query.from_user.id,
                "Для выбранной услуги сейчас нет доступных мастеров.",
            )
            await state.clear()
            return

        await state.set_state(BookingState.select_master)
        await bot.send_message(
            callback_query.from_user.id,
            "Выберите мастера:",
            reply_markup=get_masters_keyboard(masters),
        )
    finally:
        appointment_service.close()


@router.callback_query(F.data.startswith("select_master_"), BookingState.select_master)
async def process_select_master(callback_query: types.CallbackQuery, state: FSMContext) -> None:
    """Выбор мастера."""
    await callback_query.answer()
    master_id = int(callback_query.data.split("_")[2])
    await state.update_data(master_id=master_id)

    await state.set_state(BookingState.select_date)
    await bot.send_message(
        callback_query.from_user.id,
        "Выберите дату:",
        reply_markup=get_dates_keyboard(),
    )


@router.callback_query(F.data.startswith("select_date_"), BookingState.select_date)
async def process_select_date(callback_query: types.CallbackQuery, state: FSMContext) -> None:
    """Выбор даты записи."""
    await callback_query.answer()
    date_str = callback_query.data.split("_")[2]
    await state.update_data(selected_date=date_str)
    await show_booking_slots(callback_query.from_user.id, state)


@router.callback_query(F.data.startswith("booking_time_"), BookingState.select_time)
async def process_select_booking_time(callback_query: types.CallbackQuery, state: FSMContext) -> None:
    """Выбор времени записи."""
    await callback_query.answer()
    selected_time = callback_query.data.split("_")[2]
    appointment_at = build_datetime((await state.get_data())["selected_date"], selected_time)
    await state.update_data(selected_appointment_at=appointment_at.isoformat())
    await state.set_state(BookingState.enter_name)
    await bot.send_message(callback_query.from_user.id, "Ваше имя:")


@router.message(BookingState.enter_name)
async def process_enter_name(message: types.Message, state: FSMContext) -> None:
    """Ввод имени клиента."""
    is_valid, result = validate_name(message.text)
    if not is_valid:
        await message.answer(f"❌ {result}. Пожалуйста, введите имя корректно:")
        return

    await state.update_data(client_name=result)
    await state.set_state(BookingState.enter_phone)
    await message.answer("Ваш телефон (например, +79991234567):")


@router.message(BookingState.enter_phone)
async def process_enter_phone(message: types.Message, state: FSMContext) -> None:
    """Ввод телефона клиента."""
    is_valid, result = validate_phone(message.text)
    if not is_valid:
        await message.answer(f"❌ {result}. Пожалуйста, введите корректный номер телефона:")
        return

    await state.update_data(client_phone=result)
    data = await state.get_data()

    db = SessionLocal()
    try:
        master = db.query(Master).filter(Master.id == data["master_id"]).first()
        service = db.query(Service).filter(Service.id == data["service_id"]).first()

        if not master:
            await message.answer("Ошибка: мастер не найден.")
            await state.clear()
            return

        if not service:
            await message.answer("Ошибка: услуга не найдена.")
            await state.clear()
            return

        appointment_at = parse_state_datetime(data["selected_appointment_at"])
    finally:
        db.close()

    await state.set_state(BookingState.confirm)
    await message.answer(
        f"Проверьте данные:\n\n"
        f"Услуга: {service.name}\n"
        f"Мастер: {master.name}\n"
        f"Дата: {appointment_at.strftime('%d.%m.%Y %H:%M')}\n"
        f"Имя: {data['client_name']}\n"
        f"Телефон: {data['client_phone']}\n\n"
        f"Подтвердите запись:",
        reply_markup=get_confirm_keyboard(),
    )


@router.callback_query(F.data == "confirm_booking", BookingState.confirm)
async def process_confirm_booking(callback_query: types.CallbackQuery, state: FSMContext) -> None:
    """Подтверждение и создание записи."""
    await callback_query.answer()
    data = await state.get_data()
    user_id = callback_query.from_user.id

    appointment_service = AppointmentService()
    try:
        appointment_datetime = parse_state_datetime(data["selected_appointment_at"])
        appointment = appointment_service.create_appointment(
            telegram_user_id=user_id,
            client_name=data["client_name"],
            client_phone=data["client_phone"],
            master_id=data["master_id"],
            service_id=data["service_id"],
            appointment_date=appointment_datetime,
            duration=DEFAULT_BOOKING_DURATION_MINUTES,
        )

        from runtime_context import get_notification_service

        notification_service = get_notification_service()
        confirmation_sent = False
        if notification_service:
            confirmation_sent = await notification_service.send_booking_confirmation(appointment)

        if not confirmation_sent:
            await bot.send_message(
                user_id,
                f"✅ Вы успешно записались!\n\n"
                f"Мастер: {appointment.master.name}\n"
                f"Дата: {appointment.appointment_date.strftime('%d.%m.%Y %H:%M')}\n"
                f"Услуга: {appointment.service.name if appointment.service else 'Не указана'}\n\n"
                f"Отменить запись можно за 24 часа до визита.",
            )

        logger.info("Создана запись ID=%s для пользователя %s", appointment.id, user_id)
        await state.clear()
    except ValueError as error:
        logger.error("Ошибка при создании записи: %s", error)
        await state.set_state(BookingState.select_time)
        await bot.send_message(
            user_id,
            f"Ошибка: {error}\nВыберите другое время:",
            reply_markup=get_time_slots_keyboard(
                appointment_service.get_available_slots(
                    master_id=data["master_id"],
                    date=datetime.strptime(data["selected_date"], "%Y-%m-%d"),
                    service_duration=DEFAULT_BOOKING_DURATION_MINUTES,
                ),
                "booking_time",
            ),
        )
    finally:
        appointment_service.close()


@router.callback_query(F.data == "cancel_booking")
async def process_cancel_booking(callback_query: types.CallbackQuery, state: FSMContext) -> None:
    """Отмена процесса записи."""
    await callback_query.answer()
    await state.clear()
    await bot.send_message(callback_query.from_user.id, "Бронирование отменено.")


@router.callback_query(F.data == "my_appointments")
async def process_my_appointments(callback_query: types.CallbackQuery) -> None:
    """Просмотр активных записей пользователя."""
    await callback_query.answer()
    await show_client_appointments(callback_query.from_user.id)


@router.callback_query(F.data == "cancel_appointment")
async def process_cancel_appointment_menu(callback_query: types.CallbackQuery) -> None:
    """Меню отмены записи."""
    await callback_query.answer()
    await show_cancel_menu(callback_query.from_user.id)


@router.callback_query(F.data.startswith("cancel_appt_"))
async def process_cancel_specific_appointment(callback_query: types.CallbackQuery) -> None:
    """Отмена конкретной записи."""
    await callback_query.answer()
    appointment_id = int(callback_query.data.split("_")[2])

    appointment_service = AppointmentService()
    try:
        if appointment_service.cancel_appointment(appointment_id, callback_query.from_user.id):
            await bot.send_message(
                callback_query.from_user.id,
                "✅ Запись отменена. Для новой записи используйте меню ниже.",
            )
            logger.info("Отменена запись ID=%s", appointment_id)
        else:
            await bot.send_message(callback_query.from_user.id, "Не удалось отменить запись.")
    except ValueError as error:
        await bot.send_message(callback_query.from_user.id, f"❌ {error}")
    finally:
        appointment_service.close()


@router.callback_query(F.data == "reschedule_appointment")
async def process_reschedule_menu(callback_query: types.CallbackQuery, state: FSMContext) -> None:
    """Меню переноса записи."""
    await callback_query.answer()
    await show_reschedule_menu(callback_query.from_user.id, state)


@router.callback_query(F.data.startswith("reschedule_appt_"), RescheduleState.select_appointment)
async def process_reschedule_select_appointment(
    callback_query: types.CallbackQuery,
    state: FSMContext,
) -> None:
    """Выбор записи для переноса."""
    await callback_query.answer()
    appointment_id = int(callback_query.data.split("_")[2])

    db = SessionLocal()
    try:
        appointment = db.query(Appointment).filter(Appointment.id == appointment_id).first()
        if not appointment:
            await bot.send_message(callback_query.from_user.id, "Запись не найдена.")
            await state.clear()
            return

        await state.update_data(
            reschedule_appointment_id=appointment_id,
            reschedule_master_id=appointment.master_id,
        )
    finally:
        db.close()

    await state.set_state(RescheduleState.select_date)
    await bot.send_message(
        callback_query.from_user.id,
        "Выберите новую дату:",
        reply_markup=get_dates_keyboard(),
    )


@router.callback_query(F.data.startswith("select_date_"), RescheduleState.select_date)
async def process_reschedule_date(callback_query: types.CallbackQuery, state: FSMContext) -> None:
    """Выбор новой даты для переноса."""
    await callback_query.answer()
    date_str = callback_query.data.split("_")[2]
    selected_date = datetime.strptime(date_str, "%Y-%m-%d").date()
    today = datetime.now().date()

    if selected_date < today:
        await bot.send_message(
            callback_query.from_user.id,
            "❌ Нельзя перенести запись на прошедшую дату. Выберите дату сегодня или в будущем.",
        )
        return

    await state.update_data(new_date=date_str)
    await show_reschedule_slots(callback_query.from_user.id, state)


@router.callback_query(F.data.startswith("reschedule_time_"), RescheduleState.select_time)
async def process_reschedule_time(callback_query: types.CallbackQuery, state: FSMContext) -> None:
    """Выбор нового времени для переноса."""
    await callback_query.answer()
    selected_time = callback_query.data.split("_")[2]
    new_datetime = build_datetime((await state.get_data())["new_date"], selected_time)
    await state.update_data(new_appointment_at=new_datetime.isoformat())

    await state.set_state(RescheduleState.confirm)
    await bot.send_message(
        callback_query.from_user.id,
        f"Новое время: {new_datetime.strftime('%d.%m.%Y %H:%M')}\n\nПодтвердите перенос:",
        reply_markup=get_reschedule_confirm_keyboard(),
    )


@router.callback_query(F.data == "confirm_reschedule", RescheduleState.confirm)
async def process_confirm_reschedule(callback_query: types.CallbackQuery, state: FSMContext) -> None:
    """Подтверждение переноса записи."""
    await callback_query.answer()
    data = await state.get_data()
    user_id = callback_query.from_user.id

    appointment_service = AppointmentService()
    try:
        new_datetime = parse_state_datetime(data["new_appointment_at"])
        appointment = appointment_service.reschedule_appointment(
            data["reschedule_appointment_id"],
            new_datetime,
            user_id,
        )
        await bot.send_message(
            user_id,
            f"✅ Запись перенесена!\n\n"
            f"Новая дата: {appointment.appointment_date.strftime('%d.%m.%Y %H:%M')}",
        )
        logger.info("Перенесена запись ID=%s на %s", appointment.id, new_datetime)
        await state.clear()
    except ValueError as error:
        logger.error("Ошибка при переносе записи: %s", error)
        await state.set_state(RescheduleState.select_time)
        await bot.send_message(user_id, f"Ошибка: {error}")
        await show_reschedule_slots(user_id, state)
    finally:
        appointment_service.close()


@router.callback_query(F.data == "cancel_reschedule")
async def process_cancel_reschedule(callback_query: types.CallbackQuery, state: FSMContext) -> None:
    """Отмена переноса записи."""
    await callback_query.answer()
    await state.clear()
    await bot.send_message(callback_query.from_user.id, "Перенос отменен.")


@router.callback_query(F.data.startswith("review_"))
async def process_review_rating(callback_query: types.CallbackQuery, state: FSMContext) -> None:
    """Обработка выбора оценки для отзыва."""
    await callback_query.answer()

    parts = callback_query.data.split("_")
    if len(parts) != 3:
        return

    appointment_id = int(parts[1])
    rating = int(parts[2])

    await state.update_data(
        review_appointment_id=appointment_id,
        review_rating=rating,
    )

    await bot.send_message(
        callback_query.from_user.id,
        f"⭐ Спасибо за оценку {rating}!\n\n"
        f"Хотите оставить комментарий? Напишите его или отправьте /skip для пропуска.",
    )
    await state.set_state(ReviewState.enter_comment)


@router.message(ReviewState.enter_comment, F.text)
async def process_review_comment(message: types.Message, state: FSMContext) -> None:
    """Обработка комментария к отзыву."""
    data = await state.get_data()
    comment = message.text.strip()

    review_service = ReviewService()
    try:
        review_service.create_review(
            appointment_id=data["review_appointment_id"],
            rating=data["review_rating"],
            comment=comment,
            telegram_user_id=message.from_user.id,
        )

        await message.answer(
            "✅ Спасибо за ваш отзыв!\n"
            "Ваше мнение помогает нам становиться лучше."
        )
        logger.info(
            "Оставлен отзыв ID=%s, оценка=%s, комментарий=%s",
            data["review_appointment_id"],
            data["review_rating"],
            comment,
        )
    except ValueError as error:
        await message.answer(f"❌ {error}")
    finally:
        review_service.close()

    await state.clear()


@router.message(ReviewState.enter_comment, Command("skip"))
async def process_review_skip(message: types.Message, state: FSMContext) -> None:
    """Пропуск комментария к отзыву."""
    data = await state.get_data()

    review_service = ReviewService()
    try:
        review_service.create_review(
            appointment_id=data["review_appointment_id"],
            rating=data["review_rating"],
            comment=None,
            telegram_user_id=message.from_user.id,
        )

        await message.answer(
            "✅ Спасибо за ваш отзыв!\n"
            "Ваше мнение помогает нам становиться лучше."
        )
        logger.info(
            "Оставлен отзыв ID=%s, оценка=%s, без комментария",
            data["review_appointment_id"],
            data["review_rating"],
        )
    except ValueError as error:
        await message.answer(f"❌ {error}")
    finally:
        review_service.close()

    await state.clear()
