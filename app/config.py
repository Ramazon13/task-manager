"""Конфигурация приложения. Все секреты берутся из переменных окружения."""

import os

from dotenv import load_dotenv

load_dotenv()


def get_database_url() -> str:
    url = os.getenv("DATABASE_URL")
    if not url:
        raise RuntimeError(
            "Не задана переменная окружения DATABASE_URL. "
            "Скопируйте .env.example в .env и заполните его."
        )
    # Render и некоторые хостинги отдают URL вида postgres://, SQLAlchemy ждёт драйвер явно.
    if url.startswith("postgres://"):
        url = url.replace("postgres://", "postgresql+psycopg://", 1)
    elif url.startswith("postgresql://"):
        url = url.replace("postgresql://", "postgresql+psycopg://", 1)
    return url
