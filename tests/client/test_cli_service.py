"""CLI ``service`` commands: REST-first with local pidfile/log fallback when the API is unreachable."""

from __future__ import annotations

import httpx
import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from opal_think.app import create_app
from opal_think.cli import main as cli_main
from opal_think.cli.client import ApiCallError, ApiClient
from opal_think.config import ThinkConfig

runner = CliRunner()


@pytest.fixture
def api(tmp_path, monkeypatch):
    """Real app reachable through the CLI's ApiClient over a mock transport."""
    test_client = TestClient(create_app(ThinkConfig(db_path=tmp_path / "t.db")))

    def handler(request: httpx.Request) -> httpx.Response:
        return test_client.request(
            request.method,
            request.url.path + (f"?{request.url.query.decode()}" if request.url.query else ""),
            headers=dict(request.headers),
            content=request.content,
        )

    def make_client(base_url, token=None, timeout=30.0, http=None):
        return ApiClient(base_url, token, timeout, http=httpx.Client(base_url=base_url, transport=httpx.MockTransport(handler)))

    monkeypatch.setattr(cli_main, "ApiClient", make_client)
    return test_client


class DownClient(ApiClient):
    """Simulates a connection-refused service: every request raises status-0."""

    def __init__(self, base_url, token=None, timeout=30.0, http=None):
        super().__init__(base_url, token, timeout, http=httpx.Client(base_url=base_url))

    def request(self, method, path, **kwargs):
        raise ApiCallError(0, "cannot reach OPAL-THINK API: connection refused")


class ErrorClient(ApiClient):
    """Simulates a reachable API answering errors (HTTP 500)."""

    def __init__(self, base_url, token=None, timeout=30.0, http=None):
        super().__init__(base_url, token, timeout, http=httpx.Client(base_url=base_url))

    def request(self, method, path, **kwargs):
        raise ApiCallError(500, "internal server error", {"error": {"code": "internal"}})


class FakeManager:
    """Stands in for ServiceProcessManager; records local-management calls."""

    def __init__(self):
        self.calls: list[tuple] = []

    def launch(self, append=False):
        self.calls.append(("launch", append))

        class Proc:
            pid = 4321

        return Proc()

    def stop(self):
        self.calls.append(("stop",))
        return {"previous_pid": 4321}, None

    def tail_log(self, lines):
        self.calls.append(("tail_log", lines))
        return {"lines": ["line one\n", "line two\n"]}


@pytest.fixture
def manager(monkeypatch):
    mgr = FakeManager()
    monkeypatch.setattr(cli_main, "_service_manager", lambda config=None: mgr)
    return mgr


def test_start_unreachable_falls_back_to_local_launch(monkeypatch, manager) -> None:
    """Connection refused must not be an error: cold start goes through local bookkeeping."""
    monkeypatch.setattr(cli_main, "ApiClient", DownClient)
    result = runner.invoke(cli_main.think_app, ["service", "start"])
    assert result.exit_code == 0, result.output
    assert "started in background" in result.output
    assert manager.calls == [("launch", False)]


def test_start_http_error_does_not_fall_back(monkeypatch, manager) -> None:
    """A reachable API answering an HTTP error is a real failure — no local launch."""
    monkeypatch.setattr(cli_main, "ApiClient", ErrorClient)
    result = runner.invoke(cli_main.think_app, ["service", "start"])
    assert result.exit_code == 1
    assert "error" in result.output
    assert manager.calls == []


def test_start_reachable_api_uses_rest(monkeypatch, manager) -> None:
    """When the API answers, the REST route handles the start — no local launch."""

    class Resp:
        def json(self):
            return {"state": "started", "pid": 999}

    class OkClient(ApiClient):
        def __init__(self, base_url, token=None, timeout=30.0, http=None):
            super().__init__(base_url, token, timeout, http=httpx.Client(base_url=base_url))

        def request(self, method, path, **kwargs):
            return Resp()

    monkeypatch.setattr(cli_main, "ApiClient", OkClient)
    result = runner.invoke(cli_main.think_app, ["service", "start"])
    assert result.exit_code == 0, result.output
    assert manager.calls == []


def test_stop_unreachable_falls_back_to_local(monkeypatch, manager) -> None:
    monkeypatch.setattr(cli_main, "ApiClient", DownClient)
    result = runner.invoke(cli_main.think_app, ["service", "stop"])
    assert result.exit_code == 0, result.output
    assert "server stopped" in result.output
    assert manager.calls == [("stop",)]


def test_log_unreachable_falls_back_to_local_tail(monkeypatch, manager) -> None:
    monkeypatch.setattr(cli_main, "ApiClient", DownClient)
    result = runner.invoke(cli_main.think_app, ["service", "log"])
    assert result.exit_code == 0, result.output
    assert "line one" in result.output
    assert manager.calls == [("tail_log", 10)]
