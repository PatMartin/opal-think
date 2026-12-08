"""Environment and dotenv overlays for portable settings (kernel ``SettingRead.source``).

Deployment overrides never touch the persisted configuration: a setting key
``task.max_concurrent`` resolves the environment variable
``OPAL_THINK_TASK__MAX_CONCURRENT`` (uppercase, ``.`` -> ``__``, ``-`` -> ``_``).
Values parse as JSON first and fall back to a plain string, matching the CLI's
``config setting set`` value handling.

Precedence, highest first: operating-system environment, dotenv file, persisted
override, registered default. A variable is attributed to ``dotenv`` when it
appears in the resolved dotenv file (``OPAL_DOTENV_FILE``) with the same raw
value it holds in the environment — under ``load_dotenv(override=False)`` that
equality means the file supplied it; a differing value means the real
environment won.

Overlays are evaluated at read time so every consumer (providers, engine,
REST reads) sees effective values, while ``config save`` still exports only
persisted overrides. Environment variables are process-global by nature; tests
inject an explicit ``environ`` mapping instead of mutating ``os.environ``.
"""

from __future__ import annotations

import json
import os
from collections.abc import Mapping
from pathlib import Path
from typing import NamedTuple

from dotenv import dotenv_values

from opal_think.dotenv import ENV_FILE_VAR

ENV_PREFIX = "OPAL_THINK_"


def env_name(key: str) -> str:
    """Setting key -> environment variable name (``task.max_concurrent`` ->
    ``OPAL_THINK_TASK__MAX_CONCURRENT``). ``-`` normalizes to ``_``, so portable
    ids differing only in dash/underscore share one overlay variable."""
    return ENV_PREFIX + key.upper().replace(".", "__").replace("-", "_")


def _key_from_env(name: str) -> str | None:
    """Reverse :func:`env_name` for materializing dynamic keys; None when the
    variable cannot encode a setting key (no ``__`` separator)."""
    if not name.startswith(ENV_PREFIX) or "__" not in name[len(ENV_PREFIX):]:
        return None
    return name[len(ENV_PREFIX):].lower().replace("__", ".")


def parse_value(raw: str) -> object:
    """JSON first, then a plain string (same rule as the CLI)."""
    try:
        return json.loads(raw)
    except ValueError:
        return raw


class OverlayHit(NamedTuple):
    raw: str
    source: str  # "environment" | "dotenv"


class SettingOverlay:
    """Resolves environment/dotenv overlays for registered setting keys."""

    def __init__(
        self,
        environ: Mapping[str, str] | None = None,
        dotenv_path: str | os.PathLike[str] | None = None,
    ) -> None:
        self._environ: Mapping[str, str] = os.environ if environ is None else environ
        if dotenv_path is not None:
            self._dotenv_path: Path | None = Path(dotenv_path)
        elif environ is None:
            self._dotenv_path = Path(p) if (p := os.environ.get(ENV_FILE_VAR)) else None
        else:
            self._dotenv_path = None
        self._dotenv_cache_key: tuple[str, float] | None = None
        self._dotenv_cache: Mapping[str, str | None] = {}

    def _dotenv_values(self) -> Mapping[str, str | None]:
        path = self._dotenv_path
        if path is None:
            return {}
        try:
            stat = path.stat()
        except OSError:
            return {}
        cache_key = (str(path), stat.st_mtime)
        if self._dotenv_cache_key != cache_key:
            self._dotenv_cache = dotenv_values(path)
            self._dotenv_cache_key = cache_key
        return self._dotenv_cache

    def resolve(self, key: str) -> OverlayHit | None:
        """The raw overlay for ``key``, or None when no overlay variable is set."""
        name = env_name(key)
        value = self._environ.get(name)
        if value is None:
            return None
        file_value = self._dotenv_values().get(name)
        if file_value is not None and file_value == value:
            return OverlayHit(value, "dotenv")
        return OverlayHit(value, "environment")

    def overlaid_keys(self, is_registered) -> set[str]:
        """Dynamic keys materialized solely by an overlay variable (e.g. a new
        ``OPAL_THINK_PROVIDERS__X__ENABLED`` for an unregistered provider id)."""
        keys: set[str] = set()
        for name in self._environ:
            if (key := _key_from_env(name)) and is_registered(key):
                keys.add(key)
        return keys
