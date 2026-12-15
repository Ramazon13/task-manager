"""Заполнение БД тестовыми данными: python -m app.seed

Повторный запуск безопасен: если пользователи уже есть, скрипт ничего не делает.
"""

from datetime import date, timedelta

from sqlalchemy import select

from app.database import SessionLocal
from app.models import Project, Tag, Task, User


def seed() -> None:
    with SessionLocal() as db:
        if db.scalar(select(User.id).limit(1)) is not None:
            print("В БД уже есть данные, seed пропущен.")
            return

        users = [
            User(email="anna@example.com", name="Анна"),
            User(email="boris@example.com", name="Борис"),
            User(email="victor@example.com", name="Виктор"),
        ]
        db.add_all(users)
        db.flush()  # получаем id, но транзакция ещё не зафиксирована

        tags = {name: Tag(name=name) for name in ("учёба", "срочно", "дом", "работа")}
        db.add_all(tags.values())

        projects = [
            Project(name="Сессия", description="Подготовка к экзаменам", owner_id=users[0].id),
            Project(name="Ремонт", description="Ремонт квартиры", owner_id=users[1].id),
        ]
        db.add_all(projects)
        db.flush()

        today = date.today()
        statuses = ["todo", "in_progress", "done"]
        titles = [
            "Выучить билеты",
            "Сдать лабораторную",
            "Купить краску",
            "Заказать мебель",
            "Прочитать конспект",
            "Подготовить доклад",
            "Вызвать мастера",
            "Собрать шкаф",
            "Повторить формулы",
            "Записаться на консультацию",
        ]
        for i, title in enumerate(titles):
            db.add(
                Task(
                    project_id=projects[i % 2].id,
                    assignee_id=users[i % 3].id,
                    title=title,
                    status=statuses[i % 3],
                    priority=i % 3 + 1,
                    due_date=today + timedelta(days=i - 3),
                    tags=[tags["учёба" if i % 2 == 0 else "дом"], tags["срочно"]]
                    if i % 4 == 0
                    else [tags["работа"]],
                )
            )
        db.commit()
        print("Тестовые данные добавлены: 3 пользователя, 2 проекта, 10 задач.")


if __name__ == "__main__":
    seed()
