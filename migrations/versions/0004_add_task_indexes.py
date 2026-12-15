"""add task indexes

Индексы добавлены, когда появились запросы-фильтры (см. README, раздел «Индексы»).

Revision ID: 0004
Revises: 0003
"""

from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Список задач проекта с фильтром по статусу: WHERE project_id = ? AND status = ?
    op.create_index("ix_tasks_project_status", "tasks", ["project_id", "status"])
    # Просроченные задачи: WHERE due_date < today AND status != 'done'
    op.create_index("ix_tasks_due_date", "tasks", ["due_date"])
    # «Мои задачи»: WHERE assignee_id = ? (PostgreSQL сам не индексирует внешние ключи)
    op.create_index("ix_tasks_assignee_id", "tasks", ["assignee_id"])


def downgrade() -> None:
    op.drop_index("ix_tasks_assignee_id", table_name="tasks")
    op.drop_index("ix_tasks_due_date", table_name="tasks")
    op.drop_index("ix_tasks_project_status", table_name="tasks")
