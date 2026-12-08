"""Environment/dotenv overlays on portable settings (kernel SettingRead.source)."""

from __future__ import annotations

from opal_think.settings_overlay import SettingOverlay, env_name, parse_value
from opal_think.settings_registry import SettingsRegistry, SettingsStore


def _registry(tmp_path, environ=None, dotenv_path=None) -> SettingsRegistry:
    overlay = SettingOverlay(environ=environ, dotenv_path=dotenv_path)
    return SettingsRegistry(SettingsStore(tmp_path / "t.db"), overlay=overlay)


def test_env_name_mapping() -> None:
    assert env_name("task.max_concurrent") == "OPAL_THINK_TASK__MAX_CONCURRENT"
    assert env_name("providers.ollama.base_url") == "OPAL_THINK_PROVIDERS__OLLAMA__BASE_URL"
    assert env_name("persona.my-pal.model_id") == "OPAL_THINK_PERSONA__MY_PAL__MODEL_ID"


def test_parse_value() -> None:
    assert parse_value("8") == 8
    assert parse_value('"text"') == "text"
    assert parse_value("true") is True
    assert parse_value("plain") == "plain"
    assert parse_value("[1, 2]") == [1, 2]


def test_environment_overlay(tmp_path) -> None:
    registry = _registry(tmp_path, environ={"OPAL_THINK_TASK__MAX_CONCURRENT": "8"})
    item = registry.get("task.max_concurrent")
    assert item["value"] == 8
    assert item["configured_value"] == 4
    assert item["source"] == "environment"
    assert item["is_default"] is False and item["has_override"] is False


def test_overlay_masks_persisted_override(tmp_path) -> None:
    registry = _registry(tmp_path, environ={"OPAL_THINK_TASK__MAX_CONCURRENT": "8"})
    registry.store.set_many({"task.max_concurrent": 6})
    item = registry.get("task.max_concurrent")
    assert item["value"] == 8
    assert item["configured_value"] == 6
    assert item["has_override"] is True
    assert item["source"] == "environment"
    assert any(w["code"] == "masked_by_environment" for w in item["warnings"])


def test_persisted_override_without_overlay(tmp_path) -> None:
    registry = _registry(tmp_path, environ={})
    registry.store.set_many({"task.max_concurrent": 6})
    item = registry.get("task.max_concurrent")
    assert item["value"] == 6 and item["source"] == "persisted" and item["is_default"] is False


def test_invalid_overlay_ignored_with_warning(tmp_path) -> None:
    registry = _registry(tmp_path, environ={"OPAL_THINK_TASK__MAX_CONCURRENT": "lots"})
    item = registry.get("task.max_concurrent")
    assert item["value"] == 4 and item["source"] == "default"
    assert any(w["code"] == "invalid_overlay" and "OPAL_THINK_TASK__MAX_CONCURRENT" in w["message"]
               for w in item["warnings"])
    assert any(w["code"] == "invalid_overlay" for w in registry.overlay_warnings())


def test_dotenv_source_attribution(tmp_path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("OPAL_THINK_TASK__MAX_CONCURRENT=8\n", encoding="utf-8")
    # load_dotenv(override=False) semantics: the file's value lands in the environment
    registry = _registry(
        tmp_path,
        environ={"OPAL_THINK_TASK__MAX_CONCURRENT": "8"},
        dotenv_path=env_file,
    )
    assert registry.get("task.max_concurrent")["source"] == "dotenv"


def test_real_env_beats_dotenv_file(tmp_path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("OPAL_THINK_TASK__MAX_CONCURRENT=8\n", encoding="utf-8")
    # OS env holds a different value than the file -> the environment won at load time
    registry = _registry(
        tmp_path,
        environ={"OPAL_THINK_TASK__MAX_CONCURRENT": "9"},
        dotenv_path=env_file,
    )
    item = registry.get("task.max_concurrent")
    assert item["value"] == 9 and item["source"] == "environment"


def test_overlay_materializes_dynamic_key(tmp_path) -> None:
    registry = _registry(tmp_path, environ={"OPAL_THINK_PROVIDERS__MYPROV__ENABLED": "true"})
    assert "providers.myprov.enabled" in registry.registered_keys()
    item = registry.get("providers.myprov.enabled")
    assert item["value"] is True and item["source"] == "environment"


def test_overlay_never_persisted(tmp_path) -> None:
    """Temporary overrides must not leak into the stored configuration."""
    registry = _registry(tmp_path, environ={"OPAL_THINK_TASK__MAX_CONCURRENT": "8"})
    assert registry.get("task.max_concurrent")["value"] == 8
    assert registry.store.get_override("task.max_concurrent") is None
    # a second instance on the same db without the env var sees the default
    clean = _registry(tmp_path, environ={})
    assert clean.get("task.max_concurrent")["value"] == 4


def test_independent_instances(tmp_path) -> None:
    """Two registries with different injected environments resolve independently."""
    a = _registry(tmp_path / "a", environ={"OPAL_THINK_TASK__MAX_CONCURRENT": "8"})
    b = _registry(tmp_path / "b", environ={})
    assert a.get("task.max_concurrent")["value"] == 8
    assert b.get("task.max_concurrent")["value"] == 4


def test_secret_ref_overlay_still_validated(tmp_path) -> None:
    registry = _registry(tmp_path, environ={"OPAL_THINK_EVENT__CREDENTIAL_REF": "sk-raw-secret"})
    item = registry.get("event.credential_ref")
    assert item["value"] is None  # raw credential rejected
    assert any(w["code"] == "invalid_overlay" for w in item["warnings"])
    registry2 = _registry(tmp_path, environ={"OPAL_THINK_EVENT__CREDENTIAL_REF": "env:MY_TOKEN"})
    assert registry2.get("event.credential_ref")["value"] == "env:MY_TOKEN"


def test_overlay_warnings_empty_when_clean(tmp_path) -> None:
    assert _registry(tmp_path, environ={}).overlay_warnings() == []


# -- REST-level provenance ----------------------------------------------------


def test_rest_setting_read_shows_provenance(tmp_path, monkeypatch) -> None:
    from fastapi.testclient import TestClient

    from opal_think.app import create_app
    from opal_think.config import ThinkConfig

    monkeypatch.setenv("OPAL_THINK_TASK__MAX_CONCURRENT", "8")
    with TestClient(create_app(ThinkConfig(db_path=tmp_path / "t.db"))) as client:
        body = client.get("/api/v1/config/setting/task.max_concurrent").json()
        assert body["value"] == 8 and body["configured_value"] == 4
        assert body["source"] == "environment" and body["is_default"] is False
        # the flat map carries effective values too
        assert client.get("/api/v1/config/setting/").json()["task.max_concurrent"] == 8
        # overlays are never exported as persisted configuration
        snap = client.post("/api/v1/config/save", json={"destination": "response"}).json()["snapshot"]
        assert snap["settings"] == {}
