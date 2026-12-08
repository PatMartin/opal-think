"""Contract tests: /api/v1/config/setting/ ETag + If-Match semantics, validation, secret refs."""

from __future__ import annotations

from fastapi.testclient import TestClient


def _assert_error_shape(body: dict) -> None:
    error = body["error"]
    assert isinstance(error["code"], str) and error["code"]
    assert isinstance(error["message"], str) and error["message"]
    assert isinstance(error["request_id"], str) and error["request_id"]
    assert isinstance(error["transaction_id"], str) and error["transaction_id"]


def test_list_settings(client: TestClient) -> None:
    response = client.get("/api/v1/config/setting/")
    assert response.status_code == 200
    assert response.headers["ETag"].startswith('"s')
    body = response.json()
    # kernel OpalSettingsMap: flat dotted-key map only; lifecycle metadata such as
    # pending_restart_fields is never mixed into the map
    assert "pending_restart_fields" not in body
    keys = sorted(body)
    assert "task.max_concurrent" in keys
    assert "providers.ollama.base_url" in keys
    assert body["task.max_concurrent"] == 4


def test_show_setting(client: TestClient) -> None:
    response = client.get("/api/v1/config/setting/task.max_concurrent")
    assert response.status_code == 200
    assert response.headers["ETag"] == '"k0"'
    body = response.json()
    # kernel SettingRead: effective + configured + default + provenance
    assert body == {
        "key": "task.max_concurrent",
        "value": 4,
        "configured_value": 4,
        "default": 4,
        "has_override": False,
        "is_default": True,
        "source": "default",
        "restart_required": False,
        "pending_restart": False,
        "updated_at": None,
        "warnings": [],
    }


def test_show_unknown_setting(client: TestClient) -> None:
    response = client.get("/api/v1/config/setting/nope.nope")
    assert response.status_code == 404
    _assert_error_shape(response.json())


def test_malformed_setting_key(client: TestClient) -> None:
    assert client.get("/api/v1/config/setting/9bad").status_code == 422


def test_set_setting_roundtrip(client: TestClient) -> None:
    # missing If-Match -> 428
    assert client.put("/api/v1/config/setting/task.max_concurrent", json={"value": 8}).status_code == 428
    # stale If-Match -> 412
    assert (
        client.put("/api/v1/config/setting/task.max_concurrent", json={"value": 8}, headers={"If-Match": '"k9"'}).status_code
        == 412
    )
    # correct ETag -> 200 + new ETag
    etag = client.get("/api/v1/config/setting/task.max_concurrent").headers["ETag"]
    response = client.put("/api/v1/config/setting/task.max_concurrent", json={"value": 8}, headers={"If-Match": etag})
    assert response.status_code == 200
    assert response.headers["ETag"].startswith('"k')
    assert response.headers["ETag"] != '"k0"'
    body = response.json()
    assert body["value"] == 8 and body["is_default"] is False
    # collection ETag also advanced
    assert client.get("/api/v1/config/setting/").headers["ETag"] != '"s0"'


def test_set_setting_invalid_value(client: TestClient) -> None:
    etag = client.get("/api/v1/config/setting/task.max_concurrent").headers["ETag"]
    for bad in ("eight", 0, 1000, True):
        response = client.put("/api/v1/config/setting/task.max_concurrent", json={"value": bad}, headers={"If-Match": etag})
        assert response.status_code == 422, bad


def test_set_unknown_setting(client: TestClient) -> None:
    response = client.put("/api/v1/config/setting/nope.nope", json={"value": 1}, headers={"If-Match": '"k0"'})
    assert response.status_code == 404


def test_secret_reference_enforced(client: TestClient) -> None:
    etag = client.get("/api/v1/config/setting/event.credential_ref").headers["ETag"]
    raw = client.put(
        "/api/v1/config/setting/event.credential_ref", json={"value": "sk-live-secret-value"}, headers={"If-Match": etag}
    )
    assert raw.status_code == 422
    ok = client.put(
        "/api/v1/config/setting/event.credential_ref", json={"value": "env:OPAL_EVENT_TOKEN"}, headers={"If-Match": etag}
    )
    assert ok.status_code == 200
    assert ok.json()["value"] == "env:OPAL_EVENT_TOKEN"  # reference shown, never secret material


def test_remove_setting_override(client: TestClient) -> None:
    etag = client.get("/api/v1/config/setting/task.max_concurrent").headers["ETag"]
    client.put("/api/v1/config/setting/task.max_concurrent", json={"value": 8}, headers={"If-Match": etag})
    new_etag = client.get("/api/v1/config/setting/task.max_concurrent").headers["ETag"]
    assert client.delete("/api/v1/config/setting/task.max_concurrent").status_code == 428
    response = client.delete("/api/v1/config/setting/task.max_concurrent", headers={"If-Match": new_etag})
    assert response.status_code == 204
    assert "ETag" in response.headers
    body = client.get("/api/v1/config/setting/task.max_concurrent").json()
    assert body["is_default"] is True and body["value"] == 4


def test_dynamic_provider_key_lifecycle(client: TestClient) -> None:
    # new provider id fields exist by definition; read default
    shown = client.get("/api/v1/config/setting/providers.myprovider.enabled")
    assert shown.status_code == 200 and shown.json()["is_default"] is True
    keys = client.get("/api/v1/config/setting/").json()
    assert "providers.myprovider.enabled" not in keys  # not materialized yet
    etag = shown.headers["ETag"]
    created = client.put("/api/v1/config/setting/providers.myprovider.enabled", json={"value": True}, headers={"If-Match": etag})
    assert created.status_code == 200
    keys = client.get("/api/v1/config/setting/").json()
    assert "providers.myprovider.enabled" in keys  # now materialized
    # invalid provider field -> 404
    assert client.get("/api/v1/config/setting/providers.myprovider.bogus").status_code == 404
    # malformed key characters -> 422 (contract key pattern violation)
    assert client.get("/api/v1/config/setting/providers.BAD!.enabled").status_code == 422
    # well-formed but non-standard field shape -> 404
    assert client.get("/api/v1/config/setting/providers.U2PPER.enabled").status_code == 404


def test_settings_persist_across_restart(tmp_path) -> None:
    """Overrides survive a fresh app instance on the same db file."""
    from opal_think.app import create_app
    from opal_think.config import ThinkConfig

    with TestClient(create_app(ThinkConfig(db_path=tmp_path / "t.db"))) as c1:
        etag = c1.get("/api/v1/config/setting/task.max_concurrent").headers["ETag"]
        c1.put("/api/v1/config/setting/task.max_concurrent", json={"value": 9}, headers={"If-Match": etag})
    with TestClient(create_app(ThinkConfig(db_path=tmp_path / "t.db"))) as c2:
        assert c2.get("/api/v1/config/setting/task.max_concurrent").json()["value"] == 9


def test_duplicate_key_etag_second_write_fails(client: TestClient) -> None:
    """Same per-key ETag used twice: exactly one mutation succeeds (atomic check+write)."""
    etag = client.get("/api/v1/config/setting/task.max_concurrent").headers["etag"]
    ok = client.put("/api/v1/config/setting/task.max_concurrent", json={"value": 8}, headers={"If-Match": etag})
    assert ok.status_code == 200
    stale = client.put("/api/v1/config/setting/task.max_concurrent", json={"value": 9}, headers={"If-Match": etag})
    assert stale.status_code == 412


def test_collection_patch_retired(client: TestClient) -> None:
    """v0.5.0: PATCH /api/v1/config/setting/ is retired; collection writes go through config load."""
    assert client.patch("/api/v1/config/setting/", json={"task.max_concurrent": 6}).status_code in (404, 405)


def test_cross_field_validation(client: TestClient) -> None:
    """A default may not exceed its limit: default_max_steps <= max_steps_limit."""
    etag = client.get("/api/v1/config/setting/task.default_max_steps").headers["ETag"]
    response = client.put(
        "/api/v1/config/setting/task.default_max_steps", json={"value": 30}, headers={"If-Match": etag}
    )
    assert response.status_code == 422  # would exceed task.max_steps_limit (25)
    # lowering the limit below the default is likewise rejected
    etag = client.get("/api/v1/config/setting/task.max_steps_limit").headers["ETag"]
    response = client.put(
        "/api/v1/config/setting/task.max_steps_limit", json={"value": 5}, headers={"If-Match": etag}
    )
    assert response.status_code == 422
    # a coherent pair is accepted
    etag = client.get("/api/v1/config/setting/task.default_max_steps").headers["ETag"]
    response = client.put(
        "/api/v1/config/setting/task.default_max_steps", json={"value": 20}, headers={"If-Match": etag}
    )
    assert response.status_code == 200


def test_malformed_if_match_rejected(client: TestClient) -> None:
    """Kernel IfMatch: exactly one strong quoted ETag; weak/list/*/unquoted -> 422."""
    for bad in ("s1", 'W/"s1"', "*", '"s1", "s2"', '""'):
        assert (
            client.put("/api/v1/config/setting/task.max_concurrent", json={"value": 8}, headers={"If-Match": bad}).status_code
            == 422
        ), bad
        assert client.delete("/api/v1/config/setting/task.max_concurrent", headers={"If-Match": bad}).status_code == 422, bad


