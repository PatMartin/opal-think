"""Task endpoints (``/api/v1/task/`` family).

Admission is asynchronous: POST returns 202 + Location, never a completed answer. Session
links serialize active work (409 while busy); Idempotency-Key dedupes admission; the
concurrency ceiling yields 429; causation depth is bounded to prevent trigger loops.
Stream and cancel live in their own routes; there is deliberately no task deletion.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any

from fastapi import APIRouter, Depends, Header, Path, Query, Request, Response
from fastapi.responses import StreamingResponse

from opal_think.deps import get_context, get_engine, get_store
from opal_think.engine import TaskEngine
from opal_think.errors import OpalHTTPException
from opal_think.opal_context import OpalContext
from opal_think.schemas import TERMINAL_TASK_STATUSES, Task, TaskCreate, TaskStatus
from opal_think.store import ThinkStore

router = APIRouter(prefix="/api/v1/task", tags=["tasks"])

TaskId = Path(min_length=1, max_length=128)

_KEEPALIVE_SECONDS = 15.0

_TERMINAL_EVENTS = {
    "completed": "task.completed",
    "failed": "task.failed",
    "cancelled": "task.cancelled",
    "timed_out": "task.timed_out",
}


def _sse_frame(frame: dict[str, Any]) -> str:
    return f"event: {frame['type']}\ndata: {json.dumps(frame, default=str)}\n\n"


def _wire_error(row: dict[str, Any]) -> dict[str, Any] | None:
    """Contract ``TaskFailure`` is {code, message} only; durable extras (e.g.
    ``event_execution_id``) stay in the store and on the action step."""
    error = row.get("error")
    if error is None:
        return None
    return {"code": error.get("code"), "message": error.get("message")}


def _snapshot_frame(row: dict[str, Any]) -> dict[str, Any]:
    data: dict[str, Any] = {"status": row["status"]}
    if row.get("answer") is not None:
        data["answer"] = row["answer"]
    if (error := _wire_error(row)) is not None:
        data["error"] = error
    return {
        "task_id": row["id"],
        "timestamp": row["finished_at"] or row["created_at"],
        "type": _TERMINAL_EVENTS.get(row["status"], "task.progress"),
        "data": data,
    }


def _to_task(row: dict[str, Any]) -> Task:
    # Wire ``Task.persona`` is the plain selector string; rows admitted before
    # v0.6.0 may still carry the internal record {persona_id, revision, snapshot}.
    persona = row.get("persona")
    if isinstance(persona, dict):
        persona = persona.get("persona_id")
    return Task(
        id=row["id"],
        status=row["status"],
        prompt=row["prompt"],
        metadata=row.get("metadata") or {},
        session_id=row["session_id"],
        persona=persona,
        model_id=row["model_id"],
        max_steps=row["max_steps"],
        timeout_seconds=row["timeout_seconds"],
        steps_completed=row["steps_completed"],
        cancel_requested=bool(row["cancel_requested"]),
        answer=row["answer"],
        error=_wire_error(row),
        steps=row.get("steps") or [],
        created_at=row["created_at"],
        started_at=row["started_at"],
        finished_at=row["finished_at"],
    )


def _get_or_404(store: ThinkStore, task_id: str) -> dict[str, Any]:
    row = store.get_task(task_id)
    if row is None:
        raise OpalHTTPException(404, "not_found", f"task not found: {task_id}")
    return row


@router.post("/", status_code=202, operation_id="create_task", summary="Create task")
async def create_task(
    body: TaskCreate,
    request: Request,
    response: Response,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key", min_length=1, max_length=128),
    engine: TaskEngine = Depends(get_engine),
    store: ThinkStore = Depends(get_store),
    ctx: OpalContext = Depends(get_context),
) -> Task:
    # Idempotent replay resolves from durable state alone — before session/causation
    # checks and model-provider access, so a retry of an admitted task succeeds even
    # when every provider is unreachable. Fresh-admission checks below are untouched.
    if idempotency_key and (replay := engine.replay_lookup(body, idempotency_key)) is not None:
        response.headers["Location"] = str(request.url_for("show_task", task_id=replay["id"]))
        return _to_task(replay)
    session_row = None
    if body.session_id:
        session_row = store.get_session(body.session_id)
        if session_row is None:
            raise OpalHTTPException(404, "not_found", f"session not found: {body.session_id}")
    # Persona selection: the explicit task field wins; the session's default
    # persona applies when the task omits one. Unsupported persona values are
    # refused before any provider access (kernel x-opal-persona).
    persona_selector = body.persona or (session_row or {}).get("persona_id")
    persona = engine.resolve_persona(persona_selector) if persona_selector else None
    depth = engine.causation_depth(ctx.causation_id)
    if depth > engine.setting("task.max_causation_depth"):
        raise OpalHTTPException(
            422, "causation_depth_exceeded", "causation chain depth limit exceeded; refusing nested trigger"
        )
    # Kernel precedence per field: explicit request field > persona binding >
    # profile > service default.
    bound_model = ((persona or {}).get("snapshot") or {}).get("model_id")
    adapter, _, resolved_id, discovered = await engine.resolve_model(body.model_id or bound_model)
    row, replayed = engine.admit(
        body,
        resolved_model_id=resolved_id,
        persona=persona,
        causation_id=ctx.causation_id,
        causation_depth=depth,
        opal_session_id=ctx.session_id,
        opal_transaction_id=ctx.transaction_id,
        idempotency_key=idempotency_key,
    )
    response.headers["Location"] = str(request.url_for("show_task", task_id=row["id"]))
    if not replayed:
        engine.start(adapter, row, discovered)
    return _to_task(row)


@router.get("/{task_id}/stream", operation_id="watch_task", summary="Watch task output and progress")
async def watch_task(
    request: Request,
    task_id: str = TaskId,
    engine: TaskEngine = Depends(get_engine),
    store: ThinkStore = Depends(get_store),
) -> StreamingResponse:
    row = _get_or_404(store, task_id)
    if row["status"] in TERMINAL_TASK_STATUSES:
        # Late connect: deliver the terminal snapshot then close.
        async def terminal_gen():
            yield _sse_frame(_snapshot_frame(row))

        return StreamingResponse(terminal_gen(), media_type="text/event-stream")

    sub = engine.subscribe(task_id)

    async def gen():
        try:
            current = store.get_task(task_id)
            if current["status"] in TERMINAL_TASK_STATUSES:
                yield _sse_frame(_snapshot_frame(current))
                return
            yield _sse_frame(
                {
                    "task_id": task_id,
                    "timestamp": current["created_at"],
                    "type": "task.progress",
                    "data": {"summary": f"task is {current['status']}", "status": current["status"]},
                }
            )
            while True:
                try:
                    frame = await asyncio.wait_for(sub.queue.get(), timeout=_KEEPALIVE_SECONDS)
                except TimeoutError:
                    if await request.is_disconnected():
                        break
                    # Idle-watcher reconciliation: if the row reached a terminal
                    # state whose frame never surfaced on this mailbox, synthesize
                    # the terminal snapshot from the durable record rather than
                    # keep-alive forever.
                    row = store.get_task(task_id)
                    if row["status"] in TERMINAL_TASK_STATUSES:
                        yield _sse_frame(_snapshot_frame(row))
                        break
                    yield ": keep-alive\n\n"
                    continue
                if frame is None:
                    break
                yield _sse_frame(frame)
                if frame["type"] in _TERMINAL_EVENTS.values():
                    break
        finally:
            engine.unsubscribe(task_id, sub)

    return StreamingResponse(gen(), media_type="text/event-stream")


@router.post("/{task_id}/cancel", status_code=202, operation_id="cancel_task", summary="Request task cancellation")
def cancel_task(
    task_id: str = TaskId,
    idempotency_key: str | None = Header(
        default=None, alias="Idempotency-Key", min_length=1, max_length=128
    ),
    engine: TaskEngine = Depends(get_engine),
    store: ThinkStore = Depends(get_store),
) -> Task:
    row = _get_or_404(store, task_id)
    if row["status"] in TERMINAL_TASK_STATUSES:
        raise OpalHTTPException(409, "conflict", f"task is already terminal ({row['status']})")
    engine.request_cancel(task_id)
    return _to_task(store.get_task(task_id))


@router.get("/{task_id}", operation_id="show_task", summary="Show task")
def show_task(task_id: str = TaskId, store: ThinkStore = Depends(get_store)) -> Task:
    return _to_task(_get_or_404(store, task_id))


@router.get("/", operation_id="list_tasks", summary="List retained tasks")
def list_tasks(
    status: TaskStatus | None = Query(default=None),
    session_id: str | None = Query(default=None, min_length=1),
    limit: int = Query(default=50, ge=1, le=200),
    store: ThinkStore = Depends(get_store),
) -> list[Task]:
    rows = store.list_tasks(limit, status=status.value if status else None, session_id=session_id)
    return [_to_task(row) for row in rows]
