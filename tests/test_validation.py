"""
Тесты валидации данных клиентов.
"""
import pytest
from services.validation import validate_phone, normalize_phone, validate_name


class TestNormalizePhone:
    """Тесты нормализации телефонов"""

    @pytest.mark.parametrize("phone,expected", [
        # Российские номера
        ("89991234567", "+79991234567"),
        ("+79991234567", "+79991234567"),
        ("79991234567", "+79991234567"),
        ("9991234567", "+79991234567"),
        ("+7 (999) 123-45-67", "+79991234567"),
        ("8 (999) 123-45-67", "+79991234567"),
        
        # Международные номера
        ("+380501234567", "+380501234567"),  # Украина
        ("+12345678901", "+12345678901"),    # США
        ("+491234567890", "+491234567890"),  # Германия
        ("+375291234567", "+375291234567"),  # Беларусь
        ("+8613812345678", "+8613812345678"), # Китай
    ])
    def test_normalize_valid(self, phone, expected):
        """Нормализация валидных номеров"""
        assert normalize_phone(phone) == expected

    def test_normalize_empty(self):
        """Нормализация пустого номера"""
        assert normalize_phone("") == ""

    def test_normalize_letters(self):
        """Нормализация номера с буквами"""
        # Буквы удаляются
        result = normalize_phone("abc123def")
        assert result == "+123"


class TestValidatePhone:
    """Тесты валидации телефонов"""

    @pytest.mark.parametrize("phone", [
        "89991234567",
        "+79991234567",
        "9991234567",
        "+380501234567",
        "+12345678901",
        "+491234567890",
        "+7 (999) 123-45-67",
    ])
    def test_valid_phone(self, phone):
        """Валидация корректных номеров"""
        is_valid, result = validate_phone(phone)
        assert is_valid is True
        assert result.startswith("+")

    @pytest.mark.parametrize("phone,expected_error", [
        ("12345", "слишком короткий"),  # Слишком короткий
        ("+1234567890123456", "слишком длинный"),  # Слишком длинный
        ("", "короткий"),  # Пустой (считается как слишком короткий)
        ("abc", "слишком короткий"),  # Только буквы
    ])
    def test_invalid_phone(self, phone, expected_error):
        """Валидация некорректных номеров"""
        is_valid, result = validate_phone(phone)
        assert is_valid is False
        assert expected_error in result


class TestValidateName:
    """Тесты валидации имён"""

    @pytest.mark.parametrize("name,expected", [
        ("Анна", "Анна"),
        ("Мария Ивановна", "Мария Ивановна"),
        ("Jean-Pierre", "Jean-Pierre"),
        ("Ольга-Мария", "Ольга-Мария"),
        ("  Елена  ", "Елена"),  # С пробелами
        ("Anna", "Anna"),  # Латиница
    ])
    def test_valid_name(self, name, expected):
        """Валидация корректных имён"""
        is_valid, result = validate_name(name)
        assert is_valid is True
        assert result == expected

    @pytest.mark.parametrize("name,expected_error", [
        ("", "пустым"),  # Пустое
        ("   ", "пробелов"),  # Только пробелы
        ("A", "минимум 2"),  # Слишком короткое
        ("A" * 51, "слишком длинное"),  # Слишком длинное
        ("Anna123", "только буквы"),  # С цифрами
        ("Елена@Мастер", "только буквы"),  # Со спецсимволами
        ("---", "хотя бы одну букву"),  # Только дефисы
    ])
    def test_invalid_name(self, name, expected_error):
        """Валидация некорректных имён"""
        is_valid, result = validate_name(name)
        assert is_valid is False
        assert expected_error in result
