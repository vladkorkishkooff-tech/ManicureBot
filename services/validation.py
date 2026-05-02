"""
Сервис валидации данных клиентов.
Валидация и нормализация телефонов и имён.
"""
import re
from typing import Optional, Tuple


def normalize_phone(phone: str) -> str:
    """
    Нормализация телефонного номера.
    
    Приводит номер к международному формату:
    - Очищает от всех нецифровых символов (кроме + в начале)
    - Заменяет 8 на +7 для РФ/Казахстана (11 цифр)
    - Добавляет +7 если номер РФ без кода (10 цифр)
    - Добавляет + если номер без префикса
    
    :param phone: Исходный номер
    :return: Нормализованный номер в формате +XXX...
    """
    # Удаляем все нецифровые символы
    digits = re.sub(r'\D', '', phone)
    
    # Если пусто — возвращаем как есть (валидация отклонит)
    if not digits:
        return phone
    
    # Обработка различных форматов
    if len(digits) == 11 and digits.startswith('8'):
        # Российский формат: 89991234567 → +79991234567
        digits = '7' + digits[1:]
    elif len(digits) == 10 and digits[0] in '79':
        # Российский без кода: 9991234567 или 79991234567 → +79991234567
        # Проверяем, не начинается ли с 7 (может быть США +1)
        if digits.startswith('9') or (digits.startswith('7') and len(digits) == 11):
            digits = '7' + digits
        elif digits.startswith('7') and len(digits) == 10:
            # 79991234567 (10 цифр) → +79991234567
            digits = '7' + digits
    
    # Добавляем + если нет
    if not digits.startswith('+'):
        digits = '+' + digits
    
    return digits


def validate_phone(phone: str) -> Tuple[bool, str]:
    """
    Валидация телефонного номера.
    
    Требования:
    - 10-15 цифр (по стандарту ITU E.164)
    - После нормализации начинается с +
    
    :param phone: Исходный номер
    :return: Кортеж (валиден, нормализованный номер или сообщение об ошибке)
    """
    # Нормализуем
    normalized = normalize_phone(phone)
    
    # Подсчитываем цифры (без +)
    digits_only = re.sub(r'\D', '', normalized)
    digit_count = len(digits_only)
    
    # Проверка длины
    if digit_count < 10:
        return False, "Номер слишком короткий (минимум 10 цифр)"
    
    if digit_count > 15:
        return False, "Номер слишком длинный (максимум 15 цифр)"
    
    # Проверка: после нормализации должен начинаться с +
    if not normalized.startswith('+'):
        return False, "Неверный формат номера"
    
    return True, normalized


def validate_name(name: str) -> Tuple[bool, str]:
    """
    Валидация имени клиента.
    
    Требования:
    - Не пустое (после trim)
    - Длина: 2-50 символов
    - Только буквы (кириллица/латиница), пробелы, дефисы
    - Без цифр и спецсимволов
    
    :param name: Исходное имя
    :return: Кортеж (валидно, очищенное имя или сообщение об ошибке)
    """
    if not name:
        return False, "Имя не может быть пустым"
    
    # Очищаем от лишних пробелов
    cleaned = name.strip()
    
    if not cleaned:
        return False, "Имя не может состоять только из пробелов"
    
    # Проверка длины
    if len(cleaned) < 2:
        return False, "Имя должно содержать минимум 2 символа"
    
    if len(cleaned) > 50:
        return False, "Имя слишком длинное (максимум 50 символов)"
    
    # Проверка на допустимые символы (кириллица, латиница, пробелы, дефисы)
    if not re.match(r'^[a-zA-Zа-яА-ЯёЁ\s\-]+$', cleaned):
        return False, "Имя должно содержать только буквы, пробелы и дефисы"
    
    # Проверка: не должно быть только дефисов или пробелов
    if re.match(r'^[\s\-]+$', cleaned):
        return False, "Имя должно содержать хотя бы одну букву"
    
    return True, cleaned
