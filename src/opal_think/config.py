"""Typed service configuration for OPAL-THINK.

Configuration sources, lowest to highest precedence:

- built-in defaults in the Pydantic schema below,
- an optional YAML file (``--config`` / ``OPAL_THINK_CONFIG``),
- optional dotenv entries loaded by executable entry points (``dotenv.prepare``),
- operating-system environment variables (``OPAL_THINK_HOST``, ``OPAL_THINK_PORT``,
  ``OPAL_THINK_DB_PATH``),
- explicitly supplied CLI arguments (``--host`` / ``--port``).

Dotenv never overwrites an existing environment variable, and CLI options that
were not supplied never override configured values. Secrets always arrive via
environment (e.g. ``OPAL_THINK_API_TOKEN``); configuration stores *references*
(``auth.token_env``), never raw secret material.

Portable runtime settings (provider URLs, task ceilings, retention) are managed
through the REST ``/api/v1/config/setting/`` surface implemented by the settings
registry — including environment/dotenv overlays — not this bootstrap config.
"""

from __future__ import annotations

import ipaddress
import os
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field, PrivateAttr, ValidationError, model_validator


class ConfigError(ValueError):
    """Configuration input is missing, malformed, unreadable, or fails validation."""


def is_loopback(host: str) -> bool:
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return host.lower() in {"localhost", "localhost.localdomain"}


class AuthConfig(BaseModel):
    """Bearer-auth bootstrap settings; the token itself is environment-only."""

    model_config = ConfigDict(extra="forbid")

    enabled: bool = False
    token_env: str = "OPAL_THINK_API_TOKEN"


class ServerConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    host: str = "127.0.0.1"
    port: int = Field(default=8080, ge=1, le=65535)


class ThinkConfig(BaseModel):
    """Bootstrap configuration schema; mirrors the YAML document exactly."""

    model_config = ConfigDict(extra="forbid")

    server: ServerConfig = Field(default_factory=ServerConfig)
    db_path: Path = Path("var/think.db")
    auth: AuthConfig = Field(default_factory=AuthConfig)

    # File the config was loaded from, for managed restarts; not a YAML key.
    _config_path: str | None = PrivateAttr(default=None)

    @property
    def config_path(self) -> str | None:
        return self._config_path

    @model_validator(mode="after")
    def _enforce_policy(self) -> ThinkConfig:
        self.validate()
        return self

    def validate(self) -> None:
        """Suite policy: REST bearer auth is mandatory on non-loopback binds.

        Kept as an explicit method so callers that mutate fields after
        construction (CLI overrides) can re-check the same invariant."""
        if not is_loopback(self.server.host) and not self.auth.enabled:
            raise ConfigError(
                f"refusing to start: host {self.server.host!r} is non-loopback but auth.enabled is false "
                "(REST bearer auth is required on non-loopback interfaces)"
            )


def _read_yaml(path: Path) -> dict[str, Any]:
    """Safe-load a YAML mapping, distinguishing missing, unreadable, and malformed files."""
    if not path.is_file():
        raise ConfigError(f"configuration file not found: {path}")
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ConfigError(f"configuration file is not readable: {path}: {exc}") from exc
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise ConfigError(f"configuration file is malformed YAML: {path}: {exc}") from exc
    if data is None:
        return {}
    if not isinstance(data, dict):
        raise ConfigError(f"configuration file must contain a YAML mapping: {path}")
    return data


def _server_section(data: dict[str, Any]) -> dict[str, Any]:
    """The ``server`` mapping to overlay into; a non-mapping value is left for
    schema validation to reject rather than silently replaced."""
    server = data.get("server")
    if server is None:
        server = data["server"] = {}
    return server if isinstance(server, dict) else {}


def _apply_environment(data: dict[str, Any], environ: Mapping[str, str]) -> None:
    """Overlay ``OPAL_THINK_*`` deployment variables onto parsed YAML data."""
    if "OPAL_THINK_HOST" in environ:
        _server_section(data)["host"] = environ["OPAL_THINK_HOST"]
    if "OPAL_THINK_PORT" in environ:
        raw = environ["OPAL_THINK_PORT"]
        try:
            _server_section(data)["port"] = int(raw)
        except ValueError:
            raise ConfigError(f"OPAL_THINK_PORT must be an integer, got {raw!r}") from None
    if "OPAL_THINK_DB_PATH" in environ:
        data["db_path"] = environ["OPAL_THINK_DB_PATH"]


def _validate(data: dict[str, Any]) -> ThinkConfig:
    try:
        return ThinkConfig.model_validate(data)
    except ValidationError as exc:
        raise ConfigError(f"invalid configuration: {exc}") from exc


def load_config(
    path: str | os.PathLike[str] | None = None,
    *,
    environ: Mapping[str, str] | None = None,
) -> ThinkConfig:
    """Resolve the effective bootstrap configuration: YAML, then environment
    overrides, then schema validation. CLI overrides are applied by the caller
    so only explicitly supplied arguments take precedence."""
    environ = os.environ if environ is None else environ
    config_path = path or environ.get("OPAL_THINK_CONFIG")
    data = _read_yaml(Path(config_path)) if config_path else {}
    _apply_environment(data, environ)
    config = _validate(data)
    if config_path:
        config._config_path = str(config_path)
    return config


def dotenv_baseline(path: str | os.PathLike[str] | None = None) -> dict[str, object]:
    """Values used to initialize a missing ``.env``: the YAML-configured bind and
    database path plus a redacted token placeholder."""
    config_path = Path(path) if path else None
    data = _read_yaml(config_path) if config_path else {}
    config = _validate(data)
    values: dict[str, object] = {
        "OPAL_THINK_HOST": config.server.host,
        "OPAL_THINK_PORT": config.server.port,
        "OPAL_THINK_DB_PATH": config.db_path,
        "OPAL_THINK_API_TOKEN": "<set-a-token>",
    }
    if config_path:
        values["OPAL_THINK_CONFIG"] = str(config_path)
    return values
