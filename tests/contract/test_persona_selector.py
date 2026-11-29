"""Contract tests: the ``persona`` selector string (kernel ``x-opal-persona`` v2.0).

v0.6.0 retires the persona registry: ``persona`` is a plain string on
``TaskCreate``/``SessionCreate`` and on the ``Task``/``Session`` wire records.
Think's service-defined interpretation is the ``persona.<id>.*`` binding
settings; a value with no configured binding is unsupported and refused 422.
The ``Task.persona`` wire field carries only the selector string — rows stored
before the cutover keep their internal resolved record and project it to the
selector on read.
"""

from __future__ import annotations

import time

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def task_client(client: TestClient) -> TestClient:
    client.app.state.settings.store.set_many(
        {
            "providers.ollama.enabled": False,
            "providers.fake.type": "fake",
            "providers.fake.enabled": True,
        }
    )
    return client


def _bind(client: TestClient, persona: str, **fields) -> None:
    client.app.state.settings.store.set_many({f"persona.{persona}.{k}": v for k, v in fields.items()})


def _wait_terminal(client: TestClient, task_id: str, seconds: float = 5.0) -> dict:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        task = client.get(f"/api/v1/task/{task_id}").json()
        if task["status"] in {"completed", "failed", "cancelled", "timed_out"}:
            return task
        time.sleep(0.05)
    raise AssertionError(f"task {task_id} did not reach a terminal state")


def test_task_persona_selector_persisted_as_string(task_client: TestClient) -> None:
    _bind(task_client, "amy", instructions="Answer tersely.")
    response = task_client.post("/api/v1/task/", json={"prompt": "hi", "persona": "amy"})
    assert response.status_code == 202, response.text
    body = response.json()
    assert body["persona"] == "amy"
    assert task_client.get(f"/api/v1/task/{body['id']}").json()["persona"] == "amy"


def test_task_persona_unsupported_rejected(task_client: TestClient) -> None:
    """No ``persona.<id>.*`` binding configured -> unsupported value -> 422."""
    response = task_client.post("/api/v1/task/", json={"prompt": "hi", "persona": "nobody"})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_persona"


def test_task_persona_id_field_rejected(task_client: TestClient) -> None:
    """The retired ``persona_id`` field is a hard rejection (extra=forbid -> 422)."""
    response = task_client.post("/api/v1/task/", json={"prompt": "hi", "persona_id": "amy"})
    assert response.status_code == 422


def test_task_persona_model_binding_used_when_request_omits_model(task_client: TestClient) -> None:
    """Persona model binding participates in precedence: request > persona > default."""
    _bind(task_client, "amy", model_id="fake:script", instructions="x")
    body = task_client.post("/api/v1/task/", json={"prompt": "hi", "persona": "amy"}).json()
    assert body["model_id"] == "fake:script"
    # explicit request model still wins over the binding
    body = task_client.post("/api/v1/task/", json={"prompt": "hi", "persona": "amy", "model_id": "fake:echo"}).json()
    assert body["model_id"] == "fake:echo"


def test_task_persona_generation_binding_supplies_defaults(task_client: TestClient) -> None:
    _bind(task_client, "amy", generation={"max_steps": 3, "timeout_seconds": 45})
    body = task_client.post("/api/v1/task/", json={"prompt": "hi", "persona": "amy"}).json()
    assert body["max_steps"] == 3 and body["timeout_seconds"] == 45
    # explicit request fields still win
    body = task_client.post(
        "/api/v1/task/", json={"prompt": "hi", "persona": "amy", "max_steps": 9, "timeout_seconds": 90}
    ).json()
    assert body["max_steps"] == 9 and body["timeout_seconds"] == 90


def test_task_persona_instructions_reach_model(task_client: TestClient) -> None:
    """The persona instructions binding becomes a system message at execution."""
    _bind(task_client, "amy", instructions="Always reply in lowercase.")
    task_id = task_client.post("/api/v1/task/", json={"prompt": "hi", "persona": "amy"}).json()["id"]
    task = _wait_terminal(task_client, task_id)
    assert task["status"] == "completed"
    # the fake adapter records the messages it was called with
    fake = next(a for a in task_client.app.state.providers.adapters() if a.provider_id == "fake")
    assert any("Persona (amy) instructions: Always reply in lowercase." in m["content"] for m in fake.calls[0]["messages"])


def test_session_persona_stored_and_returned(task_client: TestClient) -> None:
    _bind(task_client, "amy", instructions="x")
    response = task_client.post("/api/v1/session/", json={"title": "s", "persona": "amy"})
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["persona"] == "amy"
    assert task_client.get(f"/api/v1/session/{body['id']}").json()["persona"] == "amy"


def test_session_persona_unsupported_rejected(task_client: TestClient) -> None:
    response = task_client.post("/api/v1/session/", json={"title": "s", "persona": "nobody"})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_persona"


def test_session_persona_id_field_rejected(task_client: TestClient) -> None:
    response = task_client.post("/api/v1/session/", json={"title": "s", "persona_id": "amy"})
    assert response.status_code == 422


def test_session_persona_inherited_by_task(task_client: TestClient) -> None:
    """A task without ``persona`` inherits the session's selector."""
    _bind(task_client, "amy", instructions="x")
    session_id = task_client.post("/api/v1/session/", json={"persona": "amy"}).json()["id"]
    body = task_client.post("/api/v1/task/", json={"prompt": "hi", "session_id": session_id}).json()
    assert body["persona"] == "amy"


def test_legacy_stored_persona_record_projects_to_string(task_client: TestClient) -> None:
    """Stored-format upgrade: pre-v0.6.0 rows carry the internal resolved record
    ``{persona_id, revision, snapshot}``; the wire field surfaces the selector."""
    store = task_client.app.state.store
    now = "2026-01-01T00:00:00+00:00"
    store.insert_task(
        {
            "id": "task_legacy_persona",
            "status": "completed",
            "prompt": "old",
            "model_id": "fake:echo",
            "max_steps": 8,
            "timeout_seconds": 120,
            "metadata": {},
            "cancel_requested": 0,
            "steps": [],
            "steps_completed": 1,
            "created_at": now,
            "finished_at": now,
            "persona": {"persona_id": "amy", "revision": 4, "snapshot": {"instructions": "x"}},
        }
    )
    body = task_client.get("/api/v1/task/task_legacy_persona").json()
    assert body["persona"] == "amy"
