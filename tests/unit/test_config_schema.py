"""Bootstrap configuration schema: YAML loading, env overrides, precedence, errors."""

from __future__ import annotations

from pathlib import Path

import pytest

from opal_think.config import ConfigError, ThinkConfig, dotenv_baseline, load_config


def test_defaults() -> None:
    config = load_config(environ={})
    assert config.server.host == "127.0.0.1"
    assert config.server.port == 8080
    assert config.db_path.name == "think.db"
    assert config.auth.enabled is False
    assert config.config_path is None


def test_yaml_loading(tmp_path) -> None:
    cfg_file = tmp_path / "think.yaml"
    cfg_file.write_text(
        "server:\n  host: localhost\n  port: 9090\n"
        "db_path: data/x.db\n"
        "auth:\n  enabled: true\n  token_env: MY_TOKEN\n",
        encoding="utf-8",
    )
    config = load_config(cfg_file, environ={})
    assert config.server.host == "localhost"
    assert config.server.port == 9090
    assert config.db_path == Path("data") / "x.db"
    assert config.auth.enabled is True and config.auth.token_env == "MY_TOKEN"
    assert config.config_path == str(cfg_file)


def test_empty_yaml_file(tmp_path) -> None:
    cfg_file = tmp_path / "empty.yaml"
    cfg_file.write_text("", encoding="utf-8")
    assert load_config(cfg_file, environ={}).server.port == 8080


def test_env_overrides_yaml(tmp_path) -> None:
    cfg_file = tmp_path / "think.yaml"
    cfg_file.write_text("server:\n  host: localhost\n  port: 9090\n", encoding="utf-8")
    env = {"OPAL_THINK_HOST": "127.0.0.1", "OPAL_THINK_PORT": "7070", "OPAL_THINK_DB_PATH": "env.db"}
    config = load_config(cfg_file, environ=env)
    assert config.server.host == "127.0.0.1"
    assert config.server.port == 7070
    assert str(config.db_path) == "env.db"


def test_env_config_var_selects_file(tmp_path) -> None:
    cfg_file = tmp_path / "selected.yaml"
    cfg_file.write_text("server:\n  port: 6060\n", encoding="utf-8")
    config = load_config(environ={"OPAL_THINK_CONFIG": str(cfg_file)})
    assert config.server.port == 6060
    assert config.config_path == str(cfg_file)


def test_cli_only_overrides_when_supplied(tmp_path) -> None:
    """Unspecified CLI arguments must not clobber configured values: the entry
    point applies ``--host``/``--port`` only when the user passed them."""
    cfg_file = tmp_path / "think.yaml"
    cfg_file.write_text("server:\n  host: 127.0.0.1\n  port: 9090\n", encoding="utf-8")
    env = {"OPAL_THINK_HOST": "localhost"}
    config = load_config(cfg_file, environ=env)
    # simulate __main__: only --port was supplied
    config.server.port = 5555
    assert config.server.host == "localhost"  # env still wins over YAML
    assert config.server.port == 5555


def test_missing_file(tmp_path) -> None:
    with pytest.raises(ConfigError, match="not found"):
        load_config(tmp_path / "absent.yaml", environ={})


def test_malformed_yaml(tmp_path) -> None:
    cfg_file = tmp_path / "bad.yaml"
    cfg_file.write_text("server: [unclosed\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="malformed"):
        load_config(cfg_file, environ={})


def test_non_mapping_yaml(tmp_path) -> None:
    cfg_file = tmp_path / "list.yaml"
    cfg_file.write_text("- just\n- a\n- list\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="mapping"):
        load_config(cfg_file, environ={})


def test_unknown_yaml_key_rejected(tmp_path) -> None:
    cfg_file = tmp_path / "extra.yaml"
    cfg_file.write_text("server:\n  port: 9090\nsurprise: true\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="surprise"):
        load_config(cfg_file, environ={})


def test_unknown_nested_key_rejected(tmp_path) -> None:
    cfg_file = tmp_path / "extra.yaml"
    cfg_file.write_text("server:\n  port: 9090\n  bogus: 1\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="bogus"):
        load_config(cfg_file, environ={})


def test_port_range_validated(tmp_path) -> None:
    cfg_file = tmp_path / "port.yaml"
    cfg_file.write_text("server:\n  port: 70000\n", encoding="utf-8")
    with pytest.raises(ConfigError):
        load_config(cfg_file, environ={})


def test_invalid_env_port_rejected() -> None:
    with pytest.raises(ConfigError, match="OPAL_THINK_PORT"):
        load_config(environ={"OPAL_THINK_PORT": "eighty"})


def test_non_loopback_requires_auth() -> None:
    with pytest.raises(ConfigError, match="non-loopback"):
        load_config(environ={"OPAL_THINK_HOST": "0.0.0.0"})
    # enabled auth satisfies the policy
    config = ThinkConfig.model_validate({"server": {"host": "0.0.0.0"}, "auth": {"enabled": True}})
    assert config.server.host == "0.0.0.0"


def test_dotenv_baseline(tmp_path) -> None:
    cfg_file = tmp_path / "think.yaml"
    cfg_file.write_text("server:\n  host: localhost\n  port: 9090\ndb_path: d.db\n", encoding="utf-8")
    values = dotenv_baseline(cfg_file)
    assert values["OPAL_THINK_HOST"] == "localhost"
    assert values["OPAL_THINK_PORT"] == 9090
    assert str(values["OPAL_THINK_DB_PATH"]) == "d.db"
    assert values["OPAL_THINK_API_TOKEN"] == "<set-a-token>"  # never a real secret
    assert values["OPAL_THINK_CONFIG"] == str(cfg_file)


def test_dotenv_baseline_missing_file_is_an_error(tmp_path) -> None:
    with pytest.raises(ConfigError, match="not found"):
        dotenv_baseline(tmp_path / "absent.yaml")


def test_dotenv_baseline_no_file_uses_defaults() -> None:
    values = dotenv_baseline()
    assert values["OPAL_THINK_HOST"] == "127.0.0.1"
    assert "OPAL_THINK_CONFIG" not in values
