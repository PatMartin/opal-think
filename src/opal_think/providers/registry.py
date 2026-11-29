"""Provider registry: builds adapters from settings and answers catalog questions.

Adapters are constructed per call from live settings (they hold no connections), so
``settings set providers.*`` takes effect immediately. Discovery runs adapters
concurrently; a provider that fails contributes nothing to the catalog — model entries
for undiscoverable providers are omitted rather than fabricated.
"""

from __future__ import annotations

import asyncio
from typing import Any

from opal_think.providers import DiscoveredModel, ProviderAdapter
from opal_think.providers.fake import FakeAdapter
from opal_think.providers.ollama import OllamaAdapter
from opal_think.providers.openai import OpenAIAdapter
from opal_think.settings_registry import SettingsRegistry


def provider_configs(registry: SettingsRegistry) -> dict[str, dict[str, Any]]:
    """Current ``providers.<id>.*`` values grouped by provider id."""
    items, _, _ = registry.snapshot()
    configs: dict[str, dict[str, Any]] = {}
    for setting in items:
        if not setting["key"].startswith("providers."):
            continue
        _, provider_id, field_name = setting["key"].split(".", 2)
        configs.setdefault(provider_id, {})[field_name] = setting["value"]
    return configs


class ProviderRegistry:
    def __init__(self, settings: SettingsRegistry) -> None:
        self._settings = settings
        self._adapter_cache: tuple[int, dict[str, ProviderAdapter]] | None = None

    def adapters(self) -> list[ProviderAdapter]:
        """Enabled providers as adapters; cached per settings revision so stateful fakes persist."""
        revision = self._settings.store.global_revision()
        if self._adapter_cache and self._adapter_cache[0] == revision:
            return list(self._adapter_cache[1].values())
        adapters: dict[str, ProviderAdapter] = {}
        for provider_id, cfg in provider_configs(self._settings).items():
            if not cfg.get("enabled"):
                continue
            provider_type = cfg.get("type")
            if provider_type == "ollama":
                adapters[provider_id] = OllamaAdapter(provider_id, cfg.get("base_url"))
            elif provider_type == "openai":
                adapters[provider_id] = OpenAIAdapter(provider_id, cfg.get("base_url"), cfg.get("credential_ref"))
            elif provider_type == "fake":
                adapters[provider_id] = FakeAdapter(provider_id)
        self._adapter_cache = (revision, adapters)
        return list(adapters.values())

    def adapter_for(self, provider_id: str) -> ProviderAdapter | None:
        return next((a for a in self.adapters() if a.provider_id == provider_id), None)

    async def catalog(self) -> tuple[list[tuple[ProviderAdapter, DiscoveredModel]], int]:
        """(adapter, model) pairs across enabled providers, plus the count of failed providers."""
        adapters = self.adapters()
        results = await asyncio.gather(*(a.list_models() for a in adapters), return_exceptions=True)
        pairs: list[tuple[ProviderAdapter, DiscoveredModel]] = []
        failures = 0
        for adapter, result in zip(adapters, results, strict=True):
            if isinstance(result, Exception):
                failures += 1
            else:
                pairs.extend((adapter, m) for m in result)
        return pairs, failures
