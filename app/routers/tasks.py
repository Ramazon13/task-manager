from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.database import get_db
from app.models import Project, Tag, Task, User, task_tags
from app.pagination import PageDep, paginate
from app.schemas import (
    BulkStatusUpdate,
    Page,
    Status,
    TaskCreate,
    TaskOut,
    TaskUpdate,
)

router = APIRouter(prefix="/tasks", tags=["tasks"])


def _get_task_or_404(db: Session, task_id: int) -> Task:
    task = db.scalar(select(Task).where(Task.id == task_id).options(selectinload(Task.tags)))
    if task is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Задача не найдена")
    return task


def _resolve_tags(db: Session, names: list[str]) -> list[Tag]:
    """Находит теги по именам, недостающие создаёт (в рамках той же транзакции)."""
    clean = sorted({n.strip().lower() for n in names if n.strip()})
    if not clean:
        return []
    existing = {t.name: t for t in db.scalars(select(Tag).where(Tag.name.in_(clean)))}
    tags = []
    for name in clean:
        tag = existing.get(name)
        if tag is None:
            tag = Tag(name=name)
            db.add(tag)
        tags.append(tag)
    return tags


def _check_assignee(db: Session, assignee_id: int | None) -> None:
    if assignee_id is not None and db.get(User, assignee_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Исполнитель не найден")


@router.post("", response_model=TaskOut, status_code=status.HTTP_201_CREATED)
def create_task(payload: TaskCreate, db: Session = Depends(get_db)):
    if db.get(Project, payload.project_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Проект не найден")
    _check_assignee(db, payload.assignee_id)
    data = payload.model_dump(exclude={"tags"})
    task = Task(**data, tags=_resolve_tags(db, payload.tags))
    db.add(task)
    db.commit()
    return task


@router.get("", response_model=Page[TaskOut])
def list_tasks(
    page: PageDep,
    project_id: int | None = None,
    status_: Status | None = Query(default=None, alias="status"),
    assignee_id: int | None = None,
    tag: str | None = None,
    overdue: bool = False,
    db: Session = Depends(get_db),
):
    # selectinload грузит теги всех задач страницы одним дополнительным запросом (нет N+1).
    query = select(Task).options(selectinload(Task.tags)).order_by(Task.id)
    if project_id is not None:
        query = query.where(Task.project_id == project_id)
    if status_ is not None:
        query = query.where(Task.status == status_)
    if assignee_id is not None:
        query = query.where(Task.assignee_id == assignee_id)
    if tag:
        query = query.where(
            Task.id.in_(
                select(task_tags.c.task_id)
                .join(Tag, Tag.id == task_tags.c.tag_id)
                .where(Tag.name == tag.strip().lower())
            )
        )
    if overdue:
        query = query.where(Task.due_date < date.today(), Task.status != "done")
    items, total = paginate(db, query, page)
    return Page(items=items, total=total, limit=page.limit, offset=page.offset)


@router.patch("/bulk-status", response_model=list[TaskOut])
def bulk_update_status(payload: BulkStatusUpdate, db: Session = Depends(get_db)):
    """Меняет статус сразу у нескольких задач. Всё или ничего: если хотя бы одной
    задачи нет, ничего не меняется (одна транзакция, откат при ошибке)."""
    ids = set(payload.task_ids)
    tasks = list(db.scalars(select(Task).where(Task.id.in_(ids)).options(selectinload(Task.tags))))
    missing = ids - {t.id for t in tasks}
    if missing:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Задачи не найдены: {sorted(missing)}")
    for task in tasks:
        task.status = payload.status
    db.commit()
    return sorted(tasks, key=lambda t: t.id)


@router.get("/{task_id}", response_model=TaskOut)
def get_task(task_id: int, db: Session = Depends(get_db)):
    return _get_task_or_404(db, task_id)


@router.patch("/{task_id}", response_model=TaskOut)
def update_task(task_id: int, payload: TaskUpdate, db: Session = Depends(get_db)):
    task = _get_task_or_404(db, task_id)
    data = payload.model_dump(exclude_unset=True)
    if "assignee_id" in data:
        _check_assignee(db, data["assignee_id"])
    tags = data.pop("tags", None)
    for field, value in data.items():
        setattr(task, field, value)
    if tags is not None:
        task.tags = _resolve_tags(db, tags)
    db.commit()
    return task


@router.delete("/{task_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_task(task_id: int, db: Session = Depends(get_db)):
    task = _get_task_or_404(db, task_id)
    db.delete(task)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
