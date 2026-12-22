import pytest

from fastapi import FastAPI
from fastapi.testclient import TestClient

from file_service.skills import SkillService
from file_service.skills_api import create_skills_router
from test_skills import FakeBackend, FakeRepository


@pytest.fixture
def client():
    app = FastAPI()

    service = SkillService(
        FakeBackend(), FakeRepository()
    )

    app.include_router(
        create_skills_router(service, "test-token")
    )

    return TestClient(app)


HEADERS = {
    "Authorization": "Bearer test-token",
    "X-Actor-Id": "user-1",
    "X-Trace-Id": "trace-1",
}

READ_HEADERS = {
    "Authorization": "Bearer test-token",
    "X-Trace-Id": "trace-1",
    "X-Request-Id": "request-1",
    "X-Execution-Id": "execution-1",
}

URL = "/internal/v1/skills"


def create(client):
    response = client.post(
        URL,
        headers=HEADERS,
        json={"name": "Test", "text": "Prompt"},
    )

    assert response.status_code == 201
    return response.json()


def test_create(client):
    assert create(client)["name"] == "Test"


def test_list(client):
    create(client)
    response = client.get(URL, headers=HEADERS)

    assert response.status_code == 200
    assert len(response.json()["items"]) == 1


def test_get(client):
    skill = create(client)

    response = client.get(
        f"{URL}/{skill['skill_id']}",
        headers=HEADERS,
    )

    assert response.status_code == 200
    assert response.json() == skill


def test_update(client):
    skill = create(client)

    response = client.patch(
        f"{URL}/{skill['skill_id']}",
        headers=HEADERS,
        json={"name": "Updated"},
    )

    assert response.status_code == 200
    assert response.json()["name"] == "Updated"


def test_delete(client):
    skill = create(client)

    response = client.delete(
        f"{URL}/{skill['skill_id']}",
        headers=HEADERS,
    )

    assert response.status_code == 200
    assert response.json()["accepted"] is True


def test_unauthorized(client):
    response = client.get(URL)
    assert response.status_code == 401


def test_missing_actor(client):
    headers = {
        k: v for k, v in HEADERS.items()
        if k != "X-Actor-Id"
    }

    response = client.get(URL, headers=headers)
    assert response.status_code == 400


def test_read(client):
    skill = create(client)

    response = client.post(
        f"{URL}/read",
        headers=READ_HEADERS,
        json={"skill_ids": [skill["skill_id"]]},
    )

    assert response.status_code == 200
    assert response.json()["items"] == [skill]


def test_read_missing_execution(client):
    headers = {
        k: v for k, v in READ_HEADERS.items()
        if k != "X-Execution-Id"
    }

    response = client.post(
        f"{URL}/read",
        headers=headers,
        json={"skill_ids": []},
    )

    assert response.status_code == 400


def test_read_missing_skill(client):
    response = client.post(
        f"{URL}/read",
        headers=READ_HEADERS,
        json={"skill_ids": ["missing"]},
    )

    assert response.status_code == 404


def test_read_unauthorized(client):
    response = client.post(
        f"{URL}/read",
        json={"skill_ids": []},
    )

    assert response.status_code == 401
