from fastapi import FastAPI
from sqlalchemy import text

from app.database import engine
from app.routers import projects, tasks, users

app = FastAPI(
    title="Менеджер задач",
    description="Итоговый проект: REST API для проектов и задач (FastAPI + PostgreSQL).",
    version="1.0.0",
)

app.include_router(users.router)
app.include_router(projects.router)
app.include_router(tasks.router)


@app.get("/health", tags=["service"])
def health():
    """Проверка живости сервиса и доступности БД (для хостинга и мониторинга)."""
    with engine.connect() as conn:
        conn.execute(text("SELECT 1"))
    return {"status": "ok"}
