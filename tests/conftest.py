import os

# Если DATABASE_URL не задан (локальный запуск), тесты идут на SQLite.
# В CI переменная указывает на PostgreSQL service-контейнер.
os.environ.setdefault("DATABASE_URL", "sqlite:///./test.db")

import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.database import Base, engine  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def apply_migrations():
    """Схема создаётся теми же миграциями, что и в продакшене."""
    cfg = Config("alembic.ini")
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")
    yield


@pytest.fixture(autouse=True)
def clean_tables():
    yield
    with engine.begin() as conn:
        for table in reversed(Base.metadata.sorted_tables):
            conn.execute(text(f"DELETE FROM {table.name}"))


@pytest.fixture()
def client():
    return TestClient(app)


@pytest.fixture()
def user(client):
    return client.post("/users", json={"email": "a@example.com", "name": "Анна"}).json()


@pytest.fixture()
def project(client, user):
    return client.post("/projects", json={"name": "Сессия", "owner_id": user["id"]}).json()
