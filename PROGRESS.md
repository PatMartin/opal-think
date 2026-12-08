# OPAL-THINK Remediation Progress

Evidence log per the remediation pack's reporting standard. Counts are actual;
unavailable figures are marked NOT RUN/UNKNOWN.

## Configuration architecture standardization — 2026-12-08

Kernel-`SettingRead` conformance and environment/dotenv overlays on portable
settings; Pydantic bootstrap schema.

- `config.py` rewritten: `ThinkConfig`/`ServerConfig`/`AuthConfig` are now
  Pydantic models (`extra="forbid"`, port range 1–65535, non-loopback→auth
  policy as a model validator). Missing / unreadable / malformed / non-mapping
  YAML and invalid `OPAL_THINK_*` values raise `ConfigError`; unknown YAML keys
  are rejected. `cfg.host|port` → `cfg.server.host|port` (`__main__.py`,
  `lifecycle.py` updated).
- New `settings_overlay.py`: `OPAL_THINK_<KEY>` overlays (`.`→`__`, `-`→`_`,
  JSON-then-string values), `environment > dotenv > persisted > default`
  precedence, `OPAL_DOTENV_FILE` attribution for `source: dotenv`, mtime-cached
  file reads, dynamic-key materialization from overlay variables.
- `SettingsRegistry.get` returns the kernel `SettingRead` record: `value`
  (effective), `configured_value`, `default`, `has_override`, `is_default`,
  `source`, `restart_required`, `pending_restart`, `updated_at`, `warnings`.
  Masked-persisted and invalid overlays produce structured warnings (also on
  live `config validate` and in the startup log). Overlays are never persisted.
- `OpalSettingsMap` no longer carries `pending_restart_fields` (kernel: never
  mixed into the map); SPA and `config setting list` use per-key
  `pending_restart` instead.
- Cross-field validation (`task.default_*` ≤ `task.*_limit*`) enforced on
  setting PUT and snapshot load/validate.
- Verification: `ruff check .` clean; `pytest -q` (browser + integration
  excluded) **393 passed, 1 skipped** (baseline before change: 361 + 1 skip;
  32 new tests added). Module coverage on config-focused subset: `config.py`
  98%, `settings_overlay.py` 96%, `routers/settings.py` 97%, `routers/config.py`
  83%.

## Full regression and coverage — 2026-11-30

Base: `78b27de` on `main`. Verification ran locally on Linux with Python
3.12.3, pytest 9.2.0, coverage.py 7.18.0, Node 20.19.0, and Playwright 1.65.2
with Chromium. No live credentials or external endpoints were used.

| Run | Passed | Failed | Skipped |
|---|---:|---:|---:|
| `ruff check .` | — | 0 issues | — |
| `python -m coverage run -m pytest -q -rs --junitxml=var/regression-tests.xml` with `OPAL_THINK_BROWSER=1` (128.81 s) | 375 | 0 | 21 |
| Standalone `python scripts/run_evals.py var/eval-report.json` | 17 | 0 | 1 |

The 375 pytest passes break down into 187 contract, 114 unit, 37 CLI,
19 browser-area checks (16 Chromium and 3 static), and 18 eval checks
(396 collected across `tests/` minus 20 integration + 1 eval live skip = 375
run passes). The standalone eval report counts cases, not pytest's
report-generation check. `git diff --check` passed. No failures were found —
this run requires no code fixes; only this log and coverage artifacts were
updated.

### Python coverage

| Metric | Result |
|---|---:|
| Statements | 2,911 / 3,330 (87.42%) |
| Branches | 668 / 884 (75.57%) |
| Combined | 84.93% |

Coverage measures `opal_think` Python, not JavaScript or child processes.
The lowest combined results remain the service entry point (0%), configuration
(45%), and dotenv (70%); the HTML and JSON reports under `var/` show each
missed line and branch. See [the testing guide](docs/TESTING.md#17-automated-testing)
to regenerate coverage and JUnit reports.

### Limits and residual risk

The 21 skips were seven live Ollama smoke cases, one Ollama eval, four live
OpenAI-compatible cases, five real THINK/EVENT interop cases, and four
sibling EVENT boundary cases (no sibling `../opal-event` checkout present).
CI's remote execution was not rerun (local verification only).

Estimated introduced-defect risk: **0%** — no code changed; this entry
records a clean regression pass with no fixes required.

## Full regression and coverage — 2026-11-29

Base: `d1cd2a7` on `main`. Verification ran locally on Windows with Python
3.13.3, pytest 9.2.0, coverage.py 7.17.3, Node 22.15.0, and Playwright 1.64.1
with Chromium. No live credentials or external endpoints were used.

| Run | Passed | Failed | Skipped |
|---|---:|---:|---:|
| Baseline: deterministic pytest under branch coverage (180.09 s) | 359 | 0 | 35 |
| Baseline: `pytest tests/browser -q -rs` with `OPAL_THINK_BROWSER=1` | 16 | 1 | 0 |
| Focused repros, before fix | 0 | 3 | 0 |
| Focused repros plus SPA delivery and JavaScript syntax, after fix | 5 | 0 | 0 |
| Final: `python -m coverage run -m pytest -q -rs --junitxml=var/regression-tests.xml` with `OPAL_THINK_BROWSER=1` (165.05 s) | 375 | 0 | 21 |
| Standalone `python scripts/run_evals.py var/eval-report.json` | 17 | 0 | 1 |

The final pytest passes break down into 187 contract, 114 unit, 37 CLI,
19 browser-area checks (16 Chromium and 3 static), and 18 eval checks. The
standalone eval report counts cases, not pytest's report-generation check.
Ruff and `git diff --check` passed.

### Confirmed fixes

| Failure | Root cause and fix |
|---|---|
| Reload sent no authenticated API request | The initial Ask view was visible but its loader ran only after navigation. It now loads on startup; Chromium verifies the model request carries the stored bearer token and populates the picker. |
| Ask could not select an existing session | The SPA read `sessions.items`, but the REST list returns an array. It now renders that array, preserves an available selection, and surfaces fetch failures. |
| Tasks stayed empty on a list failure | The error handler referenced an undefined variable. It now renders the API error in the table; Chromium verifies this against a simulated HTTP 503. |

All three fixes are SPA-only; REST contracts, CLI commands, and storage are
unchanged. The regression tests are in
[test_spa_smoke.py](tests/browser/test_spa_smoke.py).

### Python coverage

| Metric | Baseline | Final |
|---|---:|---:|
| Statements | 2,898 / 3,330 (87.03%) | 2,901 / 3,330 (87.12%) |
| Branches | 665 / 884 (75.23%) | 666 / 884 (75.34%) |
| Combined | 84.55% | 84.65% |

Coverage measures `opal_think` Python, not JavaScript or child processes.
The lowest combined results were the service entry point (0%), configuration
(45%), and dotenv (53%); the HTML and JSON reports show each missed line and
branch. See [the testing guide](docs/TESTING.md#17-automated-testing) to regenerate
coverage and JUnit reports.

### Limits and residual risk

The 21 final skips were seven live Ollama smoke cases, one Ollama eval, four
live OpenAI-compatible cases, five real THINK/EVENT interop cases, and four
sibling EVENT boundary cases (no sibling checkout with a virtual environment).
CI's Linux/Python 3.11 and 3.12 matrix was not rerun. The standalone eval
completed with an upstream Starlette TestClient deprecation warning.

Estimated introduced-defect risk: **5%** (subjective). The three failures
were reproduced and covered by the final browser run. That run does not
establish behavior in other browser engines or against live providers.

| Step | Repo | SHA | Branch | Date | Tests (cmd → passed/failed/skipped) | Lint | Notes |
|---|---|---|---|---|---|---|---|
| 01 | opal-think | c22317d | main | 2026-11-04 | `pytest -q` → 154/0/3 (env-gated live); `pytest tests/contract/test_openapi_surface.py` → 5/0/0 | ruff PASS | CI added (lint + test 3.11/3.12 + opt-in live job); generated-vs-contract OpenAPI inventory asserted 19 ops both directions + tamper check; `scripts/verify.sh` → VERIFY PASS. CI itself NOT RUN (no remote run yet) |
| 02 | opal-think | 950ad81 | main | 2026-11-04 | `pytest -q` → 162/0/3; `pytest tests/contract/test_spa.py` → 8/0/0 | ruff PASS | All interpolated innerHTML removed (11 sites → 2 static `""` clears); untrusted values now textContent/DOM-only; static audit test enforces it; `node --check` JS syntax PASS; SPA serves live. Browser XSS e2e NOT RUN (no browser runner) — static analysis + helper routing is the guard |
| 03 | opal-think | 622e0de | main | 2026-11-04 | `pytest -q` → 170/0/3; focused 14/14 (4 unit tool-msg + 10 contract) | ruff PASS | Adapters now own vendor wire shape (`tool_call_message`/`tool_result_message`); engine assigns deterministic call_ids, every call gets a reply msg (no orphans), >4/step → explicit `action_request_limit_exceeded` result + failed step, malformed `event` → failed step w/o EVENT submit. OpenAI history now valid (assistant tool_calls + tool_call_id). Live OpenAI NOT RUN |

## Confidence (subjective, not statistical)

- Step 01: **88%** — no runtime code touched; new tests + CI config only. Uncertainty:
  workflow hasn't executed on GitHub yet (syntax verified structurally, not by a real
  run); `uv pip install --system` semantics on CI are standard but unproven here;
  the 19-op inventory test asserts the generated contract self-consistently but can't
  catch a contract edit that also removes the code.

- Step 03: **87%** — touches the engine's multi-turn loop (the most intricate path).
  Strong evidence: wire-shape unit tests per adapter, full-conversation contract tests
  asserting round-2 message structure (assistant tool_calls + matched replies),
  over-limit and malformed-arg edge coverage, 170-test regression green. Residual:
  OpenAI's exact wire expectations verified against documented shape, not a live API;
  Ollama's tolerance for extra message keys assumed per its own format; the 4-call
  bound is new behavior but contract-silent on the number.

- Step 02: **90%** — security-critical rendering refactor but statically exhaustive:
  every `innerHTML` in the file is now a static empty clear, enforced by an audit test
  that will fail the suite on any new interpolation; `node --check` proves the
  rewritten script parses; 8/8 audit tests + full regression green; live GET `/` verified.
  Residual: no browser execution (visual/interaction parity manually unchecked, and
  `EventSource`/dynamic behavior is logic-identical but not browser-confirmed); the
  `mutedRow` colspan helper and `replaceChildren` are new DOM paths tested only
  structurally. Conservative for the security surface, capped by lack of browser automation.

| 04 | opal-think | 8d4a2d3 | main | 2026-11-04 | `pytest -q` → 176/0/3; focused 10 unit + 11 contract | ruff PASS | `normalize_execution_result` maps real EVENT Execution fields (result/stdout/stderr/exit_code/http_status/error_code/error_message) into a bounded redacted tool payload; dropped/timed_out get explanatory reasons; no fabricated fields. Live EVENT NOT RUN |

| 05 | opal-think | 93f686c | main | 2026-11-04 | `pytest -q` → 180/0/3; focused 4 deadline contract | ruff PASS | One monotonic deadline from runner start consumed by every generate/EVENT submit/poll/sleep; `flag_cancel` guarded to non-terminal (single-writer); poll sleep bounded by remaining; EVENT-side-effect disclaimer documented. Live EVENT NOT RUN |

| 06 | opal-think | b850f21 | main | 2026-11-04 | `pytest -q` → 185/0/3; focused 5 capability unit | ruff PASS | `capabilities_verified` flag on DiscoveredModel; Ollama /tags + OpenAI /v1/models mark unverified (no false tool claims); `_tools_allowed` = verified-capable OR unverified→attempt; default resolution prefers verified tool-capable via bounded /api/show scan (8) when EVENT configured, else Ollama-first alphabetical. Live Ollama show-scan NOT RUN |

| 07-11 | opal-api + opal-event | 49c2b98 / baa1783 / 4d3d8fc / 434f527 | proposal/event-self-describing-actions-1.4.1 | 2026-11-04 | opal-api: structural validation only (no suite); opal-event: `pytest tests/unit tests/contract` → 178/0, full 315-test suite TIMED OUT ~20min | ruff PASS (both) | v1.4.1 contract: 4 optional self-description fields on 3 action types, byte-identical across repos; EVENT runtime: metadata round-trips, input_schema enforced at execute (422 pre-side-effect), malformed/remote-$ref rejected, jsonschema→runtime dep |

| 10 | opal-think | fd1eb30 | main | 2026-11-04 | `pytest -q` → 191/0/3; focused 17 (4 spec unit + 13 integration) | ruff PASS | `_tool_spec` consumes description/input_schema/keywords/suggested_prompts (sanitized bounded hints); input_schema maps to `data` param; client-side jsonschema pre-validation before EVENT submit; `_call` 4xx→OpalHTTPException passthrough so EVENT 422s feed back as tool results not task failures; FakeEventClient.reject_ids. Live EVENT metadata NOT RUN (server side unverified e2e) |

| 12 | opal-think | 1775f68 | main | 2026-11-04 | `pytest -q` → 196/0/3; focused 17 settings + 3 atomic unit | ruff PASS | `set_many_checked`/`reset_checked` run precondition + mutation in one BEGIN IMMEDIATE transaction (RevisionConflict → 412); two writers with same ETag → exactly one wins (threaded, separate handles); `set_many`/`reset` kept as unchecked wrappers. NOTE: pre-existing `uv.lock` user change in opal-event still uncommitted; opal-event security test `/bin/echo` WinError 2 is a pre-existing env failure |

| 13 | opal-think | d5adc8f | main | 2026-11-04 | `pytest -q` → 203/0/3; focused 7 lifecycle contract | ruff PASS | Session `updated_at` now bumps on task insert (insert_task_conn) + terminal finish (update_task finished_at); retention sweep + session delete cascade idempotency rows (no orphan keys, no dead-task replay → fresh admission); stale replay deletes entry and re-admits. Deterministic time via direct row backdating |

| 14 | opal-think | ca9f9d4 | main | 2026-11-04 | `pytest -q` → 205/0/3; focused 10 SPA audit | ruff PASS; `node --check` OK | SPA completes lifecycle: fetch-based SSE reader (Authorization-capable, EventSource removed), sessionStorage token (no URL/localStorage), cancel button, tasks+sessions Load-more cursors, model detail panel, Ask session picker refresh; README documents same-origin/auth/CSRF posture. Browser e2e NOT RUN (no runner) |

| 15 | opal-think | (pending) | main | 2026-11-04 | `pytest -q` → 215/0/4 (3 live ollama + 1 live eval); `pytest tests/eval` → 14/0/1; `scripts/run_evals.py` → report.json 14/13/0/1 | ruff PASS | Evalsets expanded to all P0 surfaces: multi-tool, shell stdout normalization, failed/rejected/422/unavailable EVENT, absolute deadline, cooperative cancel, step-limit overflow, idempotent replay, schema-rejected args; `generate_report` writes machine-readable counts+cases+env provenance (python/platform/git sha, live-vs-simulated markers); `live_ollama.yaml` opt-in via env |

| 16 | opal-think | (pending) | main | 2026-11-08 | `pytest -q` → 305/0/18 (live/env-gated skips); focused 25 persona+info contract/CLI | ruff PASS | Contract v1.5.0→v1.6.0 + kernel 1.2.0→1.6.0 vendored byte-identical; plural→singular path renames across REST/CLI/SPA/tests (hard cutover — surface test asserts 27 ops exact); new persona family (SQLite personas table sharing settings `meta.revision` `"s<n>"`, If-Match 428/422/412, 409 dup, OpalValidationReport); new info/info_ping; EVENT adapter → singular action/execution paths; SPA personas view |

| 17 | opal-think | 8810383 | main | 2026-11-10 | `pytest -q` → 334/0/31 (env-gated skips); `OPAL_THINK_BROWSER=1 pytest tests/browser` → 16/0/0 (real chromium) | ruff PASS | Contract v1.6.0→v1.7.1 + kernel 1.7.1: new /profile/ (think-owned suite registry, opaque foreign compartments, `settings` preset applied atomically on activate), /backup/ (OpalConfigExport bundle, tar.gz archives, atomic If-Match import/restore, empty body = self round-trip), /service/ (ServiceProcessManager ported from opal-event: pidfile child, restart-self via WAIT_FOR_PID); CLI restructured to contract tree (`config {setting,persona,profile}`, `backup`, `info live|ready`, REST-first `service` — no back-compat aliases); SPA gains profiles/backup/service views |

## Round 2 — action permissions, replay, receipts, personas, watcher terminal state

Review base: `3661dcb`. Sibling `../opal-event` checkout: `d483762` on
`proposal/event-self-describing-actions` lineage, contract `opal_event_v1.7.1.yaml`
(runtime 1.7.1). EVENT execute-scoped token surface (auth.py): `GET /api/v1/action/`,
`GET /api/v1/action/{id}`, `GET /api/v1/topic/`, `POST /api/v1/action/{id}/execute`,
`GET /api/v1/execution/`, `GET /api/v1/execution/{id}` — fail-closed, no admin.
Named `ScopedPrincipal`s can narrow execute to an `actions` allowlist and
`own_receipts_only` (execution reads limited to receipts the principal admitted;
`owner` recorded at execute). Execute accepts `Idempotency-Key` (scoped to
action+caller): same key+payload fingerprint returns the stored receipt, different
payload is 409 — retry-safe admission. `X-Opal-Chain-Depth` declares hop depth,
`>= security.max_chain_depth` (default 16) is refused 422.

Traced flow (opal-think @ e544df6):
- **Admission** `routers/tasks.py::create_task`: session 404 -> causation-depth bound ->
  `engine.resolve_model` (provider I/O) -> `engine.admit` (one locked txn: idempotency
  lookup+body-hash compare, session-busy 409, ceiling 429, insert + key record).
- **Model resolution** `engine.resolve_model`: explicit `model_id` -> `adapter_for` +
  `show_model` (503 unreachable / 422 unknown); default -> `catalog()` + bounded
  `/api/show` scan preferring verified generative (+tool-capable when EVENT set).
- **Tool selection** `engine._execute`: `list_actions` -> `allowed` = **every** enabled
  action id (any enabled action invocable); `_select_tools` only bounds which specs are
  *advertised* (16 specs / 8 KiB) — selection is not a permission boundary.
- **EVENT submission** `_run_action`: name check vs `allowed`, client-side
  `input_schema` validation, `execute` then poll `get_execution` (0.5 s) to terminal;
  the execution_id is recorded ONLY in the post-poll action step — nothing durable
  between submit and terminal receipt.
- **Storage** `ThinkStore`: `tasks`, `idempotency`, `sessions` tables; step log JSON on
  the task row; `fail_active_tasks` reaps orphans at startup (surfaces last
  `execution_id` in the error).
- **Cancellation** `request_cancel` -> `flag_cancel` (non-terminal rows only) + asyncio
  Event; runner is single writer of terminal state. EVENT-side executions already
  admitted are NOT cancelled (documented limitation).
- **SSE** `subscribe`/`_emit`: per-watcher `asyncio.Queue(maxsize=512)`; `put_nowait`
  drops on QueueFull — terminal frame AND the `None` close sentinel can both be
  dropped, so a saturated watcher may never observe terminal state (step 6 target).

Baseline failure reproduction: same-key replay with the provider down -> **503**
(`resolve_model` precedes `admit`, so replay needs a live catalog). Verified at
e544df6: POST + `Idempotency-Key: k-1` admitted `task_75d2…`, `providers.fake.enabled`
flipped false, identical POST -> 503 `unavailable` instead of 202 replay.

Contract gaps found while tracing (for later steps): `TaskCreate` has no `persona_id`
field; `OpalPersona*` kernel schemas carry `persona_id/name/description/voice_id/
enabled/origin` only — no model/instructions/generation fields. Step 5 needs a
contract amendment. `x-opal-event-integration` note still says scoped permissions are
"proposed, not implemented in EVENT 1.4.0" — stale vs EVENT 1.7.1 (step 7 target).

| Step | Repo | SHA | Branch | Date | Tests (cmd → passed/failed/skipped) | Lint | Notes |
|---|---|---|---|---|---|---|---|
| r2-01 | opal-think | e544df6 | main | 2026-11-17 | `pytest -q` → 357/0/33 (env-gated live/browser); focused `test_tasks + test_task_stream_cancel + test_task_deadline + test_event_client + test_event_integration + test_event_http_boundary + test_personas` → 77/0/0 | ruff PASS | Baseline recorded (trace + EVENT token scope above). Pre-existing uncommitted `cli/main.py`+`test_cli_tree.py` tree-render refactor left untouched. Idempotency replay failure REPRODUCES (503 on provider-down replay). EVENT 1.7.1 @ d483762 verified. Live EVENT/Ollama NOT RUN (env-gated) |
| r2-02 | opal-think | e7f40eb | main | 2026-11-17 | `pytest -q` → 364/0/33; focused 64/0/1; new `test_action_permissions` 7/0 | ruff PASS | New registered setting `event.action_allowlist` (null default = model-only; list = explicit permission). `allowed` = allowlist ∩ credential-visible ∩ enabled — enforced at advertisement AND execution (`unknown_or_disabled_action` rejection). EVENT unreachable with a non-empty allowlist -> observable model-only degradation (failed reasoning step `action discovery failed` + `telemetry.event_discovery`). `want_tools` default-model gate now requires an allowlist too. Composes automatically with EVENT named-principal `actions` narrowing (discovery projection already filters). Test harnesses updated for the revision-cache invariant: `set_many` AFTER `set_script` returns a fresh adapter without the script. No contract change |
| r2-03 | opal-think | 7087ea4 | main | 2026-11-17 | `pytest tests/contract tests/eval tests/unit/test_orphan_reap.py tests/unit/test_retention.py` → 216/0/1; new `test_task_replay` 5/0 | ruff PASS | `create_task` now runs `engine.replay_lookup` (durable idempotency + body-hash compare, zero provider calls) BEFORE session/causation checks and `resolve_model`. Same-key+same-body retry returns the stored task with provider fully offline; same-key+different-body is 409 offline; the in-transaction re-check inside `admit` remains the authoritative arbiter — threaded double-admit yields exactly one fresh + one replay, one task row. Baseline 503-replay bug fixed. Fresh admissions unchanged (session 404 -> depth -> resolve -> atomic admit -> start). No contract change |
| r2-04 | opal-think | f66d2ec | main | 2026-11-17 | `pytest -q` → 376/0/33; new `test_event_receipts` 7/0 | ruff PASS | Durable receipts: action step written `started`+`execution_id` at submit (before emit/poll), updated in place to terminal via `store.update_action_step` — one call = one step record. Every execute carries stable `Idempotency-Key` (`task_id:call_id`, sanitized); ambiguous 5xx/lost-response -> exactly ONE keyed retry (EVENT>=1.7 dedups to same receipt; older versions at most one duplicate, never a loop); 4xx never retried. Interrupt semantics explicit: cancel-during-submit -> `cancelled` step "admission status unknown"; cancel-while-polling -> `cancelled` step "EVENT execution is not cancelled"; deadline -> `timed_out`; poll error -> `failed`, receipt retained; restart -> `fail_active_tasks` exposes `event_execution_id` (durable + step + message). `X-Opal-Chain-Depth`=causation_depth+1 propagated. Latent bug FIXED: `error.event_execution_id` violated contract TaskFailure (additionalProperties:false) — reaped tasks with receipts 500'd on GET; wire now projects {code,message} and the id rides the step + message text. `mock_http_event` upgraded to 1.7.1 keyed dedup + dropped-response simulation. No contract change |
| r2-05 | opal-think | (pending) | main | 2026-11-17 | `pytest tests/contract tests/unit tests/eval` → 341/0/1; `pytest tests/client` → 41/0; new `test_task_persona` 9/0 | ruff PASS | Persona resolution per kernel x-opal-persona: `persona.<id>.{model_id,instructions,generation}` dynamic settings are Think's service-local binding fields; `voice_id` stays the Say binding (recorded for consumers). Selection: `TaskCreate.persona_id` > `Session.persona_id` (new additive contract fields) > none; unknown -> 422 invalid_persona, disabled -> 422 persona_disabled (record stays readable). Per-field precedence request > binding > profile-as-settings > default: model resolves via `body.model_id or binding.model_id`; `max_steps`/`timeout_seconds` via `body.field or binding.generation.field or task.default_*` (still clamped); instructions inject as a provenance-tagged system message. Resolved `{persona_id, revision("s<n>" int), snapshot}` persists on the task row and surfaces as `Task.persona` — historical tasks keep the exact binding they ran under. Contract AMENDED (additive, vendored both copies byte-identical): `TaskCreate.persona_id`, `SessionCreate.persona_id`+read field, `Task.persona`(TaskPersona). |
| r2-06 | opal-think | (pending) | main | 2026-11-17 | `pytest tests/contract tests/unit` → 329/0/0 (after fix); new `test_task_stream_terminal` 7/0 | ruff PASS | Terminal-delivery guarantee: new `_Subscriber` mailbox (maxsize 512 — per-watcher bound unchanged). Live frames still drop silently on saturation (contract: no replay), but terminal frames + the `None` close sentinel are RESERVED — `_reserve` evicts the oldest live frame until placed, so a saturated watcher can never be stranded. `sub.dropped` counts backpressure losses. Router: `watch_task` keeps-alive every `_KEEPALIVE_SECONDS`(15s) and on each idle tick reconciles the durable row — a missed terminal is synthesized via `_snapshot_frame` rather than keep-alive-ing forever. `_run.finally` now closes subscribers when the runner exits without a terminal transition (abnormal): watchers get the stream's end, never a fabricated event; the row stays honest until the orphan reaper marks it. Tests: saturation>600 frames still lands terminal+sentinel, per-terminal-type reservation, boundedness, runner-loss close + idle-reconcile synthesized failure, disconnect/reconnect snapshot, cancellation/timeout over the wire. No contract change |
| r2-06 | opal-think | a52ba29 | main | 2026-11-17 | `pytest tests/contract tests/unit` → 329/0/1 (then 330/0 after test fix); new `test_task_stream_terminal` 7/0 | ruff PASS | Terminal-delivery guarantee: new `_Subscriber` mailbox (maxsize 512 — per-watcher bound unchanged). Live frames still drop on saturation (contract: no replay), but terminal frames + the `None` close sentinel are RESERVED — `_reserve` evicts the oldest live frame until placed, so a saturated watcher can never be stranded. `sub.dropped` counts backpressure losses. `watch_task` keep-alive tick (`_KEEPALIVE_SECONDS`, 15s default) now reconciles the durable row and synthesizes the terminal snapshot if the frame was somehow missed. `_run.finally` closes subscribers when the runner exits without a terminal transition: watchers see the stream end, no fabricated event, row stays honest until the reaper marks it. Tests: >600-frame saturation still lands terminal+sentinel for all four terminal types, boundedness, runner-loss close + idle-reconcile synthesized failure (portal.call cancels the runner on its own loop), disconnect/reconnect snapshot, cancellation + timeout over the wire. No contract change |
| r2-07 | opal-think | (pending) | main | 2026-11-17 | `pytest tests/integration/test_local_event_boundary.py` → 4/0 LIVE EVENT | ruff PASS | Verified the boundary on agreed versions: Think contract 1.7.1, EVENT 1.7.1 (sibling d483762). `test_local_event_boundary` boots the REAL opal-event service on loopback (SQLite + executor, rest_auth enabled) with an `execute`-scoped named principal `think` narrowed to `actions: [count_marker]` + `own_receipts_only` — model simulated (fake:script), EVENT fully live. Verified: narrowed catalog returns only the permitted action; hidden action 404 on show+execute; publish route 403 for execute scope; keyed retry (same key+payload) returns the SAME execution (one admission), key+different payload -> 409; X-Opal-Chain-Depth >=16 -> 422 live; end-to-end scripted task -> real execute -> durable execution_id receipt retrievable by the scoped token -> SSE watcher observes task.completed; exactly +1 execution admitted. Docs: README (contract v1.7.1, action permissions, receipts/interruption semantics, personas, reserved SSE terminal, verification table, limitations re: no EVENT cancel), TESTING §16 + persona bindings §5, spec x-opal-event-integration note now records the verified 1.7.1 behavior (was 'proposed, not implemented in 1.4.0'). Vendored spec re-synced byte-identical. |

## Round 3 — contract v0.5.0 → v0.6.0 migration (contract slimming)

Target: `openapi/opal_think_v0.6.0.yaml` (2e136852…) + kernel v0.6.0 (5c5be5b4…),
vendored byte-identical at `src/opal_think/contract/`. Clean cutover — no shims.

| Step | Repo | SHA | Branch | Date | Tests (cmd → passed/failed/skipped) | Lint | Notes |
|---|---|---|---|---|---|---|---|
| r3-01 | opal-think | ca41a07 | main | 2026-11-28 | `pytest -q` (coverage) → 359/0/35 (env-gated live/browser); new `test_persona_selector` 11/0 | ruff PASS | Retired surfaces gone: /health* (3 ops), /persona* (6 ops), CLI `persona`+`info` groups, SPA personas view + health banner; settings moved /setting→/config/setting (same kernel pathItems, ETag/precondition semantics unchanged); `resources.personas` snapshot section → `unknown_section` on validate/load. Persona is now a plain selector string (x-opal-persona v2.0): `TaskCreate.persona`/`SessionCreate.persona`/`Session.persona`/`Task.persona` = `OpalPersona`; old `persona_id` fields 422 via extra=forbid. Think interpretation = `persona.<id>.*` bindings; selector with no binding → 422 `invalid_persona`. Pre-existing defect FIXED: `migrate_profile_record` folded `id`/`name`/`is_active` into `modules` on config-load round-trips. Legacy stored `{persona_id,revision,snapshot}` task records project the selector on the wire. CLI gained `--persona` on task add/ask/session add/chat. e2e over real HTTP: retired paths 404, settings 200+ETag, persona task+session+CLI verified, config save/load/validate round-trip green |

## Round 4 — contract v0.6.0 → v0.7.0 migration (version-only revision)

Target: `openapi/opal_think_v0.7.0.yaml` (22516b45…) + kernel v0.7.0 (cb8ae67d…),
vendored byte-identical at `src/opal_think/contract/`. Resolved target validated:
175 `$ref`s resolve, 27 operations. Structural parse confirms old and target are
**identical except `info.version`** — no operation, schema, header, error, or
extension changes; `/api/v1` prefix preserved. Clean cutover — no shims.

| Step | Repo | SHA | Branch | Date | Tests (cmd → passed/failed/skipped) | Lint | Notes |
|---|---|---|---|---|---|---|---|
| r4-01 | opal-think | (pending) | main | 2026-11-30 | baseline `coverage run -m pytest -q -rs` → 358/1/37 (pre-existing failure: `test_vendored_contract_identical_to_openapi_source` FileNotFoundError on deleted v0.6.0 pin); focused `test_contract_file + test_openapi_surface` → 8/0; `pytest tests/contract` → 187/0; final `coverage run -m pytest -q -rs` → **359/0/37**; `scripts/run_evals.py` → 17/0/1 (skipped_live); `scripts/verify.sh` → VERIFY PASS | ruff PASS | Version-only bump: `__version__`/`API_VERSION` 0.6.0→0.7.0 (FastAPI `/openapi.json` reports 0.7.0, 27 ops); vendored spec+kernel re-copied byte-identical (sha256 verified); test pins updated (`VENDORED` map → v0.7.0, two version asserts); current-contract docstring/comment refs moved to v0.7.0 (`app.py`, `schemas.py`, `routers/{config,profiles,service}.py`, `__main__.py`, `settings_registry.py`, `README.md`, 3 test docstrings); historical "v0.6.0 retired…" notes retained. Coverage 2898/3330 stmts (87.03%), 666/884 branches (75.34%), combined 84.58% (+0.03pp vs baseline). e2e over real HTTP on :8091: `/openapi.json` 0.7.0, ETag-guarded setting PUTs, fake provider task 202→completed (`echo: say hello`), idempotent replay same task id, 404 OpalError envelope. Browser smoke NOT RUN (opt-in); live providers/EVENT NOT RUN (env-gated) |
