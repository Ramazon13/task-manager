from datetime import date, timedelta

from sqlalchemy import event, text

from app.database import engine


def make_task(client, project, **extra):
    payload = {"project_id": project["id"], "title": "Задача", **extra}
    response = client.post("/tasks", json=payload)
    assert response.status_code == 201, response.text
    return response.json()


# ---------- служебное ----------
def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


# ---------- users ----------
def test_create_user_and_duplicate_email(client):
    body = {"email": "Boris@Example.com", "name": "Борис"}
    first = client.post("/users", json=body)
    assert first.status_code == 201
    assert first.json()["email"] == "boris@example.com"
    assert client.post("/users", json=body).status_code == 409


def test_create_user_validation(client):
    assert client.post("/users", json={"email": "не-почта", "name": "X"}).status_code == 422
    assert client.post("/users", json={"email": "a@b.ru", "name": ""}).status_code == 422


def test_update_and_delete_user(client, user):
    patched = client.patch(f"/users/{user['id']}", json={"name": "Анна П."})
    assert patched.status_code == 200 and patched.json()["name"] == "Анна П."
    assert client.delete(f"/users/{user['id']}").status_code == 204
    assert client.get(f"/users/{user['id']}").status_code == 404


def test_users_pagination(client):
    for i in range(5):
        client.post("/users", json={"email": f"u{i}@example.com", "name": f"U{i}"})
    page = client.get("/users", params={"limit": 2, "offset": 2}).json()
    assert page["total"] == 5 and len(page["items"]) == 2 and page["offset"] == 2
    assert client.get("/users", params={"limit": 0}).status_code == 422


# ---------- projects ----------
def test_project_requires_existing_owner(client):
    response = client.post("/projects", json={"name": "P", "owner_id": 999})
    assert response.status_code == 404


def test_project_name_unique_per_owner(client, user, project):
    again = client.post("/projects", json={"name": project["name"], "owner_id": user["id"]})
    assert again.status_code == 409


def test_deleting_project_removes_its_tasks(client, project):
    task = make_task(client, project)
    assert client.delete(f"/projects/{project['id']}").status_code == 204
    assert client.get(f"/tasks/{task['id']}").status_code == 404


# ---------- tasks ----------
def test_task_crud(client, project):
    task = make_task(client, project, priority=3, tags=["Учёба", "учёба", "срочно"])
    assert task["status"] == "todo"
    assert sorted(t["name"] for t in task["tags"]) == ["срочно", "учёба"]

    patched = client.patch(f"/tasks/{task['id']}", json={"status": "in_progress", "tags": ["дом"]})
    assert patched.status_code == 200
    assert patched.json()["status"] == "in_progress"
    assert [t["name"] for t in patched.json()["tags"]] == ["дом"]

    assert client.delete(f"/tasks/{task['id']}").status_code == 204
    assert client.delete(f"/tasks/{task['id']}").status_code == 404


def test_task_validation(client, project):
    base = {"project_id": project["id"], "title": "X"}
    assert client.post("/tasks", json={**base, "status": "wrong"}).status_code == 422
    assert client.post("/tasks", json={**base, "priority": 5}).status_code == 422
    assert client.post("/tasks", json={"project_id": 999, "title": "X"}).status_code == 404
    assert client.post("/tasks", json={**base, "assignee_id": 999}).status_code == 404


def test_database_check_constraint_rejects_bad_status(project):
    """Ограничение работает на уровне БД, даже если обойти валидацию приложения."""
    import sqlalchemy.exc

    try:
        with engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO tasks (project_id, title, status, priority) "
                    "VALUES (:p, 'x', 'bogus', 2)"
                ),
                {"p": project["id"]},
            )
    except sqlalchemy.exc.IntegrityError:
        return
    raise AssertionError("CHECK-ограничение не сработало")


def test_task_filters(client, project, user):
    yesterday = (date.today() - timedelta(days=1)).isoformat()
    make_task(client, project, title="старая", due_date=yesterday, tags=["срочно"])
    make_task(client, project, title="сделана", due_date=yesterday, status="done")
    make_task(client, project, title="моя", assignee_id=user["id"])

    def titles(**params):
        items = client.get("/tasks", params=params).json()["items"]
        return sorted(t["title"] for t in items)

    assert titles(overdue="true") == ["старая"]
    assert titles(status="done") == ["сделана"]
    assert titles(assignee_id=user["id"]) == ["моя"]
    assert titles(tag="Срочно") == ["старая"]
    assert titles(project_id=project["id"]) == ["моя", "сделана", "старая"]


def test_bulk_status_is_atomic(client, project):
    ids = [make_task(client, project, title=f"t{i}")["id"] for i in range(3)]

    ok = client.patch("/tasks/bulk-status", json={"task_ids": ids, "status": "done"})
    assert ok.status_code == 200
    assert {t["status"] for t in ok.json()} == {"done"}

    # Одна несуществующая задача: ничего не меняется
    client.patch("/tasks/bulk-status", json={"task_ids": ids, "status": "todo"})
    bad = client.patch("/tasks/bulk-status", json={"task_ids": [*ids, 9999], "status": "done"})
    assert bad.status_code == 404
    statuses = {t["status"] for t in client.get("/tasks").json()["items"]}
    assert statuses == {"todo"}


def test_task_list_has_no_n_plus_one(client, project):
    for i in range(6):
        make_task(client, project, title=f"t{i}", tags=[f"tag{i}", "common"])

    statements: list[str] = []

    def count(_conn, _cursor, statement, *_args):
        if statement.lstrip().upper().startswith("SELECT"):
            statements.append(statement)

    event.listen(engine, "before_cursor_execute", count)
    try:
        response = client.get("/tasks", params={"limit": 6})
    finally:
        event.remove(engine, "before_cursor_execute", count)

    assert len(response.json()["items"]) == 6
    # COUNT + страница задач + теги страницы одним запросом = 3, не зависит от числа задач
    assert len(statements) <= 3, statements
