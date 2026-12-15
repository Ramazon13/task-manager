# Менеджер задач

![CI](https://github.com/OWNER/REPO/actions/workflows/ci.yml/badge.svg)

REST API для управления проектами и задачами: пользователи, проекты, задачи со статусами,
приоритетами, дедлайнами, исполнителями и тегами. Итоговый проект курса по Python.

**Стек:** Python 3.12, FastAPI, SQLAlchemy 2, Alembic, PostgreSQL 16, pytest, ruff, GitHub Actions, Render.

> Замените `OWNER/REPO` в бейдже выше на путь к вашему репозиторию на GitHub.

## Быстрый старт

```bash
# 1. Окружение и зависимости
python -m venv venv
source venv/bin/activate            # Windows: venv\Scripts\activate
pip install -r requirements-dev.txt

# 2. Конфигурация (секреты только в .env, он не попадает в git)
cp .env.example .env                # при необходимости поправьте пароль

# 3. PostgreSQL (нужен Docker; либо используйте свой сервер и поправьте DATABASE_URL)
docker compose up -d db

# 4. Схема БД одной командой: применяет все миграции на пустую базу
alembic upgrade head

# 5. Тестовые данные (необязательно)
python -m app.seed

# 6. Запуск
uvicorn app.main:app --reload
```

Документация API (Swagger) открывается на <http://127.0.0.1:8000/docs>.

## Хранилище и модель данных

- **Сущности:** `users` (пользователи), `projects` (проекты пользователя), `tasks` (задачи проекта),
  `tags` и связующая `task_tags` (теги задач, связь многие-ко-многим).
- **Связи:** пользователь 1 — N проектов; проект 1 — N задач; задача N — M тегов;
  у задачи есть необязательный исполнитель (пользователь).
- **Почему PostgreSQL:** данные строго структурированы и связаны ссылками, нужны транзакции,
  внешние ключи и составные ограничения. Это естественная задача для реляционной СУБД.
- **Ограничения на уровне БД:** `NOT NULL` на обязательных полях; `UNIQUE` на `users.email`,
  `tags.name` и на пару `(owner_id, name)` в проектах; `CHECK` на статус
  (`todo`/`in_progress`/`done`) и приоритет (1–3); внешние ключи с `ON DELETE CASCADE`
  (удаление проекта удаляет его задачи) и `ON DELETE SET NULL` (удаление пользователя снимает
  его с задач). Остальное (формат email, длины строк, существование проекта и исполнителя
  в запросе) проверяется в коде через Pydantic и явные проверки в обработчиках.

## Миграции

Схема хранится в `migrations/versions/` как упорядоченные файлы Alembic, по одному на этап разработки:

| Файл | Что делает |
|------|-----------|
| `0001_create_users` | таблица пользователей |
| `0002_create_projects` | проекты, внешний ключ на пользователя |
| `0003_create_tasks` | задачи, CHECK-ограничения |
| `0004_add_task_indexes` | индексы под реальные запросы |
| `0005_create_tags` | теги и связь «многие-ко-многим» |

Применить на пустую БД: `alembic upgrade head`. Откатить всё: `alembic downgrade base`.
Миграции не объединяются (squash) после завершения проекта.

## Индексы

Помимо первичных ключей, созданы три индекса (миграция `0004`):

| Индекс | Колонки | Под какой запрос |
|--------|---------|------------------|
| `ix_tasks_project_status` | `(project_id, status)` | `GET /tasks?project_id=…&status=…`: доска задач проекта по статусам |
| `ix_tasks_due_date` | `(due_date)` | `GET /tasks?overdue=true`: поиск просроченных задач (`due_date < today AND status != 'done'`) |
| `ix_tasks_assignee_id` | `(assignee_id)` | `GET /tasks?assignee_id=…`: «мои задачи»; PostgreSQL не индексирует внешние ключи автоматически |

## REST API

| Метод | Путь | Описание | Успех | Ошибки |
|-------|------|----------|-------|--------|
| POST | `/users` | создать пользователя | 201 | 409 (email занят), 422 |
| GET | `/users` | список (пагинация) | 200 | 422 |
| GET | `/users/{id}` | один пользователь | 200 | 404 |
| PATCH | `/users/{id}` | изменить имя | 200 | 404, 422 |
| DELETE | `/users/{id}` | удалить | 204 | 404 |
| POST | `/projects` | создать проект | 201 | 404 (нет владельца), 409 (имя занято), 422 |
| GET | `/projects` | список, фильтр `owner_id` | 200 | 422 |
| GET / PATCH / DELETE | `/projects/{id}` | чтение, изменение, удаление | 200 / 200 / 204 | 404, 409, 422 |
| POST | `/tasks` | создать задачу (с тегами) | 201 | 404 (нет проекта или исполнителя), 422 |
| GET | `/tasks` | список с фильтрами | 200 | 422 |
| GET / PATCH / DELETE | `/tasks/{id}` | чтение, изменение, удаление | 200 / 200 / 204 | 404, 422 |
| PATCH | `/tasks/bulk-status` | сменить статус нескольким задачам | 200 | 404, 422 |
| GET | `/health` | проверка сервиса и БД | 200 | |

Фильтры `GET /tasks`: `project_id`, `status`, `assignee_id`, `tag`, `overdue=true`.
Пагинация: `limit` (1–100, по умолчанию 20) и `offset`. Ответ списка:
`{"items": [...], "total": 42, "limit": 20, "offset": 0}`.

Пример:

```bash
curl -X POST localhost:8000/users -H "Content-Type: application/json" \
  -d '{"email": "anna@example.com", "name": "Анна"}'

curl -X POST localhost:8000/tasks -H "Content-Type: application/json" \
  -d '{"project_id": 1, "title": "Сдать проект", "due_date": "2026-12-25", "tags": ["учёба"]}'
```

## Запросы: пагинация, N+1, атомарность

- **Пагинация:** все списки отдаются страницами (`LIMIT/OFFSET` и отдельный `COUNT`).
- **N+1:** теги задач загружаются через `selectinload`: на страницу задач приходится
  фиксированное число запросов (количество, страница, теги страницы) независимо от числа задач.
  Это проверяет тест `test_task_list_has_no_n_plus_one`.
- **Атомарность:** `PATCH /tasks/bulk-status` меняет статусы в одной транзакции по принципу
  «всё или ничего»: если хотя бы одной задачи не существует, не меняется ни одна.
  Создание задачи вместе с новыми тегами также фиксируется одним `COMMIT`.

## Тесты

```bash
pytest -q
```

Тесты используют те же миграции, что и продакшен (`alembic upgrade head`). Если `DATABASE_URL`
не задан, они идут на локальном SQLite; в CI и при желании локально
(`DATABASE_URL=postgresql+psycopg://...`) на PostgreSQL. Покрыто: CRUD, валидация, коды
ответов, уникальность, каскадное удаление, фильтры, CHECK-ограничение на уровне БД,
атомарность массового обновления и отсутствие N+1.

## CI/CD

[![CI](https://github.com/OWNER/REPO/actions/workflows/ci.yml/badge.svg)](https://github.com/OWNER/REPO/actions/workflows/ci.yml)

- **CI** (`.github/workflows/ci.yml`) запускается при каждом `push` и `pull request`:
  установка зависимостей → линтер `ruff` → развёртывание схемы на чистой БД PostgreSQL
  (service-контейнер) через `alembic upgrade head` → `pytest`.
- **CD** (`.github/workflows/cd.yml`) запускается после успешного CI на ветке `main`:
  дёргает deploy hook на Render и проверяет `/health`. При старте приложения на Render
  выполняется `alembic upgrade head` (см. `render.yaml`), то есть изменения схемы
  применяются сразу после выкладки.
- **Секреты** хранятся в GitHub Secrets (`RENDER_DEPLOY_HOOK_URL`, `APP_URL`) и в настройках
  Render (`DATABASE_URL`). В репозитории их нет.

### Настройка деплоя на Render

1. На Render выберите **New → Blueprint** и укажите репозиторий (используется `render.yaml`).
2. В настройках созданного сервиса скопируйте **Deploy Hook** и публичный URL сервиса.
3. В GitHub: **Settings → Secrets and variables → Actions → New repository secret**:
   `RENDER_DEPLOY_HOOK_URL` (адрес хука) и `APP_URL` (например, `https://task-manager.onrender.com`).

## Структура проекта

```
app/
  main.py          точка входа FastAPI, /health
  config.py        чтение переменных окружения
  database.py      engine, сессия, Base
  models.py        ORM-модели и ограничения
  schemas.py       Pydantic-схемы запросов и ответов
  pagination.py    общая пагинация
  routers/         users.py, projects.py, tasks.py
  seed.py          тестовые данные
migrations/        Alembic: env.py и versions/0001…0005
tests/             pytest
.github/workflows/ ci.yml, cd.yml
render.yaml        описание деплоя на Render
```
