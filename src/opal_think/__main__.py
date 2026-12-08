"""``opal-think-svc`` entry point: load config, enforce loopback/auth policy, run uvicorn."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import typer
import uvicorn

from opal_think.config import ConfigError, dotenv_baseline, load_config
from opal_think.dotenv import DotenvError, prepare

svc_app = typer.Typer(help="Run the OPAL-THINK REST service.", pretty_exceptions_enable=False)


@svc_app.callback(invoke_without_command=True)
def run(
    config: str = typer.Option(None, "--config", help="YAML config file [env: OPAL_THINK_CONFIG]"),
    host: str = typer.Option(None, "--host", help="Bind host [env: OPAL_THINK_HOST]"),
    port: int = typer.Option(None, "--port", help="Bind port [env: OPAL_THINK_PORT]"),
    env_file: str = typer.Option(None, "--env-file", help="Load this dotenv file instead of ./.env"),
    no_env_file: bool = typer.Option(False, "--no-env-file", help="Disable dotenv loading and .env initialization"),
) -> None:
    try:
        baseline = dotenv_baseline(config)
        prepare(env_file=env_file, no_env_file=no_env_file, baseline=baseline)
        cfg = load_config(config)
    except (DotenvError, ConfigError) as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(2) from exc
    if host:
        cfg.server.host = host
    if port:
        cfg.server.port = port
    try:
        cfg.validate()
    except ConfigError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(2) from exc

    # Managed-server protocol (v0.7.0 kernel `service` tag): when launched by
    # POST /api/v1/service/start with a restart pending, hold off binding until the
    # parent pids have exited so the port frees cleanly.
    wait_pids = os.environ.get("OPAL_THINK_WAIT_FOR_PID")
    if wait_pids:
        from opal_think.lifecycle import wait_for_pids

        wait_for_pids([p for p in wait_pids.split(",") if p.strip()])

    from opal_think.app import create_app

    # Record the real server pid for `opal think service stop` — the spawning CLI's
    # Popen pid can differ (venv python.exe is a shim that re-execs the interpreter).
    # The managed lifecycle spawner overrides the location via OPAL_THINK_PID_FILE.
    pid_file = Path(os.environ.get("OPAL_THINK_PID_FILE") or Path("logs") / "opal_think.pid")
    pid_file.parent.mkdir(parents=True, exist_ok=True)
    pid_file.write_text(str(os.getpid()), encoding="utf-8")
    try:
        uvicorn.run(create_app(cfg), host=cfg.server.host, port=cfg.server.port)
    finally:
        pid_file.unlink(missing_ok=True)


def main() -> int:
    svc_app()
    return 0


if __name__ == "__main__":
    sys.exit(main())
