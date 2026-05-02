#!/usr/bin/env python3
"""
Утилита для подготовки БД.

По умолчанию:
1. Применяет Alembic-миграции до head.
2. Заполняет справочные данные по умолчанию.
"""
import logging
import sys

from database import ensure_database_schema, run_migrations, seed_reference_data


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger(__name__)

SUPPORTED_COMMANDS = {"prepare", "upgrade", "seed", "check"}


def main() -> int:
    command = sys.argv[1].lower() if len(sys.argv) > 1 else "prepare"

    if command not in SUPPORTED_COMMANDS:
        logger.error(
            "Неизвестная команда `%s`. Доступно: %s",
            command,
            ", ".join(sorted(SUPPORTED_COMMANDS)),
        )
        return 1

    if command in {"prepare", "upgrade"}:
        run_migrations()

    if command in {"prepare", "seed"}:
        ensure_database_schema(auto_migrate=False)
        seed_reference_data()

    if command == "check":
        ensure_database_schema(auto_migrate=False)
        logger.info("Схема БД готова")

    logger.info("Команда `%s` выполнена успешно", command)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
