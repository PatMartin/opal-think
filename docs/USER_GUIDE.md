# OPAL-THINK User Guide

OPAL-THINK is the guarded reasoning service of the OPAL suite. It accepts units of
work ("tasks") over REST, reasons through a pluggable model provider (Ollama,
OpenAI-compatible, or a deterministic `fake` provider for testing), and may act on
the world **only** through actions registered and authorized by OPAL-EVENT — it
never turns model output into shell commands, URLs, or Python directly.

This guide explains the concepts, configuration, and interfaces you need to run
and use OPAL-THINK day to day. It is organized by concept rather than as a
step-by-step walkthrough; for a sequential, copy-paste exercise of every REST
operation see [the testing guide](TESTING.md), and for ready-made prompts and
cross-module recipes see [the cookbook](COOKBOOK.md).

## Table of contents

- [1. What OPAL-THINK is (and is not)](#1-what-opal-think-is-and-is-not)
- [2. Install and run](#2-install-and-run)
- [3. Configuring the service](#3-configuring-the-service)
- [4. Authentication](#4-authentication)
- [5. Core concepts](#5-core-concepts)
  - [5.1 Tasks](#51-tasks)
  - [5.2 Sessions](#52-sessions)
  - [5.3 Models and providers](#53-models-and-providers)
  - [5.4 Personas](#54-personas)
  - [5.5 Settings](#55-settings)
  - [5.6 Profiles](#56-profiles)
  - [5.7 Configuration snapshots](#57-configuration-snapshots)
  - [5.8 Managing the service process](#58-managing-the-service-process)
- [6. Using the CLI](#6-using-the-cli)
- [7. Using the REST API directly](#7-using-the-rest-api-directly)
- [8. The web SPA](#8-the-web-spa)
- [9. Governed actions via OPAL-EVENT](#9-governed-actions-via-opal-event)
- [10. Errors and troubleshooting](#10-errors-and-troubleshooting)
- [11. Where to go next](#11-where-to-go-next)

## 1. What OPAL-THINK is (and is not)

- **A reasoning and task-coordination service.** You submit a prompt (a task);
  THINK selects a model, runs a bounded reasoning loop, and returns a durable
  result. `ask` and `chat` are CLI conveniences over the same task lifecycle —
  not a separate engine.
- **Model-neutral.** Provider adapters (Ollama, OpenAI-compatible, `fake`) sit
  behind a common interface; switching providers does not change task
  semantics.
- **Action-guarded.** THINK cannot execute shell commands, hit arbitrary URLs,
  or run Python on a model's say-so. The only side effects it can request are
  OPAL-EVENT actions that are both registered in EVENT and explicitly
  permitted by THINK's own `event.action_allowlist` setting.
- **REST-first.** The REST API (contract: [`openapi/opal_think_v0.7.0.yaml`](../openapi/opal_think_v0.7.0.yaml))
  is the single source of behavior. The Typer CLI (`opal think ...`) and the
  bundled single-file SPA are both clients of that API over HTTP — neither
  reads the database or calls a model provider directly.
- **Independent by default.** OPAL-THINK runs standalone with no other OPAL
  module present. OPAL-EVENT is required only if you want it to invoke
  governed actions; LISTEN/LOOK/SAY integrations are entirely optional and
  happen at the HTTP boundary (see [section 9](#9-governed-actions-via-opal-event)
  and the cookbook's cross-OPAL recipes).

## 2. Install and run

```bash
python -m venv .venv && source .venv/bin/activate   # or: uv venv && source .venv/bin/activate
pip install -e ".[dev]"                              # or: uv pip install -e ".[dev]"
opal-think-svc                                        # binds 127.0.0.1:8080; SPA served at /
```

In another terminal, point the CLI at the running service:

```bash
export OPAL_THINK_API_URL=http://127.0.0.1:8080
opal think model list          # empty until a provider is enabled and reachable
```

By default only the `ollama` provider is registered, enabled, and pointed at
`http://127.0.0.1:11434`. With no reachable provider the model catalog is
empty and task admission honestly returns `503 unavailable`. For a
dependency-free smoke test, enable the built-in deterministic provider:

```bash
opal think config setting set providers.fake.type '"fake"'
opal think config setting set providers.fake.enabled true
opal think model list           # fake:echo, fake:script
opal think ask "hello" --model fake:echo
```

## 3. Configuring the service

OPAL-THINK has two distinct configuration layers:

1. **Bootstrap configuration** — host, port, database path, and auth policy.
   Set once at process startup via an optional YAML file and/or environment
   variables; changing these requires a restart.
2. **Portable runtime settings** — provider URLs, task ceilings, retention
   windows, persona bindings, and the EVENT connection. Managed at runtime
   through the REST `/api/v1/config/setting/` surface (or `opal think config
   setting ...`); see [5.5 Settings](#55-settings).

### Bootstrap configuration file

```yaml
# think.yaml
server:
  host: 127.0.0.1
  port: 8080
auth:
  enabled: false
  token_env: OPAL_THINK_API_TOKEN
db_path: var/think.db
```

```bash
opal-think-svc --config think.yaml
# or: OPAL_THINK_CONFIG=think.yaml opal-think-svc
```

### Environment variables

| Variable | Purpose |
|---|---|
| `OPAL_THINK_CONFIG` | Path to the YAML bootstrap config file |
| `OPAL_THINK_HOST` | Overrides `server.host` (and the file default `127.0.0.1`) |
| `OPAL_THINK_PORT` | Overrides `server.port` (and the file default `8080`) |
| `OPAL_THINK_DB_PATH` | Overrides `db_path` (default `var/think.db`) |
| `OPAL_THINK_API_TOKEN` | Bearer token value when `auth.enabled` is true; also read by the CLI as the client credential |
| `OPAL_THINK_API_URL` | Base URL the CLI talks to (default `http://127.0.0.1:8080`) |
| `OPAL_THINK_<KEY>` | Deployment overlay for any registered portable setting, dots replaced by `__` — e.g. `OPAL_THINK_TASK__MAX_CONCURRENT`; see [5.5 Settings](#55-settings) |

Environment variables always take precedence over the YAML file; see
[.env.example](../.env.example) for the same variables in dotenv form.
The bootstrap YAML file is validated against a strict schema: unknown
keys are rejected, and a missing, unreadable, or malformed file fails
with a clear error at startup.

### Dotenv (`.env`)

Both `opal-think-svc` and `opal think ...` load `./.env` by default (relative
to the current directory only — parent directories are not searched),
creating a safe snapshot on first run if one does not exist. Use
`--env-file PATH` to point at another file, or `--no-env-file` to disable
loading entirely. Full precedence rules, startup behavior, and the
OPAL-orchestrator subprocess contract are in [docs/DOTENV.md](DOTENV.md).

## 4. Authentication

Loopback binds (`127.0.0.1`, `::1`, `localhost`) may run unauthenticated —
this is the default. Binding to any non-loopback address **requires**
`auth.enabled: true` and fails fast at startup otherwise (suite-wide policy,
enforced in [`config.py`](../src/opal_think/config.py)).

When auth is enabled, every route except the SPA's `GET /` requires
`Authorization: Bearer <token>`, where `<token>` is the value of the
environment variable named by `auth.token_env` (default
`OPAL_THINK_API_TOKEN`):

- Missing/invalid token → `401 unauthorized`.
- Auth enabled but the token environment variable is unset → `503
  auth_misconfigured` (a deployment mistake, not a client error).

```bash
export OPAL_THINK_API_TOKEN=a-disposable-test-token
opal-think-svc --config think-auth.yaml   # auth.enabled: true in the file
# in another shell:
opal think --token "$OPAL_THINK_API_TOKEN" model list
# or export OPAL_THINK_API_TOKEN in the client shell and omit --token
```

Correlation headers (`X-Opal-Session-Id`, `X-Opal-Transaction-Id`,
`X-Opal-Causation-Id`, `X-Opal-Request-Id`) are never authorization —
they trace requests across OPAL modules and are safe to log.

## 5. Core concepts

### 5.1 Tasks

A **task** is the universal unit of work: `POST /api/v1/task/` admits it and
returns `202 Accepted` with a `Location` header — admission means *accepted*,
never *completed*. Terminal states are `completed`, `failed`, `cancelled`, and
`timed_out`; non-terminal are `queued` and `running`.

Key behaviors:

- **Bounded by default.** `max_steps` (default 8, hard ceiling
  `task.max_steps_limit` = 25) and `timeout_seconds` (default 120, hard
  ceiling `task.timeout_limit_seconds` = 600) always clamp to the
  configured limits, even when a persona or caller asks for more.
- **Idempotent admission.** An `Idempotency-Key` header lets a retried POST
  with the identical body replay the original `202` response from durable
  state — no provider call is made on replay, so it works even if every
  model provider is down. The same key with a *different* body is `409
  conflict`.
- **Concurrency and session limits.** A session may have only one active
  (queued/running) task at a time (`409 conflict` otherwise); the whole
  service admits at most `task.max_concurrent` (default 4) active tasks
  (`429 rate_limited` otherwise).
- **Causation depth.** Tasks triggered by other tasks (e.g. via an
  EVENT-triggered chain) are bounded by `task.max_causation_depth` (default
  8) to prevent trigger loops (`422 causation_depth_exceeded`).
- **Cooperative cancellation.** `POST /{task_id}/cancel` requests a
  cancellation; it does not roll back an EVENT action that has already been
  submitted (EVENT exposes no cancel operation — see
  [section 9](#9-governed-actions-via-opal-event)). Cancelling a terminal
  task is `409 conflict`.
- **No delete, bounded retention.** There is deliberately no task DELETE.
  Terminal tasks older than `task.retention_days` (default 30) are swept at
  startup, as are sessions idle past `session.retention_days` (default 30,
  which cascades their task history).
- **Streaming.** `GET /{task_id}/stream` is a Server-Sent Events feed of
  `task.started/progress/output/action/completed/failed/cancelled/timed_out`
  frames. Live frames can drop under backpressure (no replay promised), but
  the terminal frame and stream close are reserved — a slow watcher is never
  stranded without a final state. Connecting after the task is already
  terminal returns the stored snapshot once, then closes.
- **Hidden reasoning never leaks.** `<think>…</think>` blocks some models
  emit are stripped from both the final answer and every streamed delta.

### 5.2 Sessions

A **session** is an optional durable conversation container. Creating one
does not start a task; passing `session_id` on a task serializes that task
into the session's history so later tasks share context. Removing a session
also removes its retained task records, and is refused (`409 conflict`)
while any linked task is still queued or running. Listing sessions/tasks
returns a bounded, newest-first set via a `--limit`/`limit` parameter — there
is no server-side pagination cursor.

### 5.3 Models and providers

Models are **discovered**, never installed, through configured providers:
Ollama (`providers.ollama.*`, enabled by default against
`http://127.0.0.1:11434`), an OpenAI-compatible endpoint
(`providers.openai.*`, disabled by default), and the built-in deterministic
`fake` provider for testing. Model IDs are opaque `<provider>:<name>`
strings (e.g. `ollama:llama3.2`); an unreachable provider is omitted from the
catalog, and an empty catalog from every enabled provider is `503
unavailable`.

When a task omits `model_id`, THINK resolves a default: the configured
`models.default_id` setting if set, otherwise the first available Ollama
model (alphabetically), preferring one that is actually generative (not
embedding-only) and — only when EVENT actions are permitted for this
service — tool-capable, verified via a bounded `/api/show` scan.

### 5.4 Personas

A **persona** is a plain selector string on a task or session (kernel
`x-opal-persona` v2.0 — there is no persona registry or CRUD). THINK
interprets a selector through its own settings:
`persona.<id>.model_id` / `.instructions` / `.generation`
(`{max_steps, timeout_seconds}`). A selector with no configured binding is
refused with `422 invalid_persona`.

Precedence per field is: **explicit task field > persona binding > service
default**. A task without an explicit persona inherits its session's
default persona (set at `session add` time).

```bash
opal think config setting set persona.amy.model_id '"fake:echo"'
opal think config setting set persona.amy.instructions '"Answer tersely."'
opal think config setting set persona.amy.generation '{"max_steps": 4, "timeout_seconds": 300}'
opal think ask "status report" --persona amy
```

### 5.5 Settings

**Settings** are the portable, flat configuration map covering providers,
task ceilings, retention, the EVENT connection, and persona bindings. Only
*registered* keys are accepted:

- **Fixed keys** with built-in defaults: `models.default_id`,
  `event.base_url`, `event.credential_ref`, `event.action_allowlist`,
  `task.default_max_steps`, `task.max_steps_limit`,
  `task.default_timeout_seconds`, `task.timeout_limit_seconds`,
  `task.max_concurrent`, `task.max_causation_depth`, `task.retention_days`,
  `session.retention_days`, and the seeded `providers.ollama.*` /
  `providers.openai.*` rows.
- **Dynamic keys** matching `providers.<id>.{type,base_url,enabled,
  credential_ref}` or `persona.<id>.{model_id,instructions,generation}` —
  these materialize on first `set`, so new providers or personas need no
  schema change.

Mutations are guarded by a strong `ETag`/`If-Match` precondition: missing →
`428 precondition_required`, malformed (not exactly one quoted strong tag) →
`422 invalid_if_match`, stale → `412 precondition_failed`. The CLI
auto-fetches the current ETag unless you pass `--if-match` yourself. A
per-key `DELETE` resets that key to its registered default — there is no
true deletion. Secret-bearing settings (`*.credential_ref`) only ever store
a *reference* (`env:NAME` or a bare `ENV_VAR_NAME`), never raw credential
material.

**Deployment overlays.** Every registered key also accepts a non-persistent
override through the environment variable `OPAL_THINK_<KEY>` — the key
uppercased with `.` → `__` and `-` → `_` (e.g. `task.max_concurrent` →
`OPAL_THINK_TASK__MAX_CONCURRENT`,
`providers.ollama.base_url` → `OPAL_THINK_PROVIDERS__OLLAMA__BASE_URL`).
Overlay values parse as JSON first, then as plain strings — the same rule as
the CLI. The precedence is OS environment > `.env` file > persisted override
> registered default, mirroring the bootstrap chain. Overlays are evaluated
at read time, so providers, the task engine, and the REST map all see
effective values — yet they are **never persisted**: `config save` exports
persisted overrides only, and a dynamically materialized key
(e.g. `OPAL_THINK_PROVIDERS__MYPROV__ENABLED`) appears in the settings map
without any stored row. An overlay value that fails the setting's validation
is ignored (the configured value stands) and reported as a structured
warning on the setting record, on live `config validate`, and in the startup
log.

**Read model (kernel `SettingRead`).** Single-key GET/PUT responses carry
`value` (the *effective* value after overlays), `configured_value` (the
persisted value), `default`, `has_override`, `is_default`, `source`
(`default`/`persisted`/`dotenv`/`environment` — the provenance of the
effective value), `restart_required`, `pending_restart`, `updated_at`, and
`warnings`. The collection `GET /api/v1/config/setting/` returns the flat
kernel `OpalSettingsMap` — registered keys to effective values only;
lifecycle metadata is never mixed into the map.

```bash
opal think config setting list                       # flat map of effective values
opal think config setting show task.max_concurrent   # SettingRead incl. provenance
opal think config setting set task.max_concurrent 8
opal think config setting remove task.max_concurrent  # back to the default (4)
```

No currently registered setting requires a restart to take effect. Were one
registered, its `SettingRead` would carry `pending_restart: true` until the
restart, and `config load` results would name it in `pending_restart_fields`.

### 5.6 Profiles

A **profile** is a portable, namespaced document: an opaque `id`, a closed
`shared` object (currently must be empty), and a `modules` map of
per-service compartments. OPAL-THINK is the suite's profile registry but its
own `opal-think` compartment is a closed, empty schema — so activating a
profile is a **local selection only**; it changes no live settings. Foreign
modules' compartments are stored and returned verbatim, never interpreted.
Profiles share the same configuration revision as settings (`"s<n>"` ETag);
every mutation requires `If-Match` with the same 428/422/412 semantics as
settings. At most one profile may be active at a time; zero is legal.

### 5.7 Configuration snapshots

`POST /api/v1/config/{save,load,validate}` capture or restore the entire
portable configuration (settings overrides + the profile catalog) as one
`OpalConfigSnapshot` envelope — never task/session history, runtime state, or
secrets.

- **Save** (`destination: managed` by default) atomically writes the
  snapshot beside the SQLite database (`opal-think.snapshot.json`);
  `destination: response` only returns it (what the CLI's `--out` writes to
  a file). Save never mutates live configuration.
- **Load** atomically replaces the *entire* live configuration from a
  supplied snapshot, or from the managed snapshot when none is supplied
  (`404` if none was ever saved). Requires `If-Match`; a failed validation or
  write leaves the live configuration untouched. An explicit `null`
  snapshot is `422 invalid_snapshot` — omit the field instead.
- **Validate** performs the same structural and semantic checks (unknown
  setting keys, out-of-range values, duplicate profile ids/names, more than
  one `is_active` profile, unknown resource sections) without ever mutating
  anything, against either a supplied candidate or the live configuration.

```bash
opal think config save --out backup.json
opal think config validate --in backup.json
opal think config load --in backup.json
```

### 5.8 Managing the service process

`opal think service {start,stop,log}` manages the `opal-think-svc` process
in the background without an attached terminal. It calls the REST
`/api/v1/service/*` routes first (so a remote service can manage itself);
when the API is unreachable it falls back to the same pidfile/log
bookkeeping locally — the fallback is what lets `service start` cold-start a
stopped service. Output goes to `logs/opal_think.log` (truncated per start
unless `--append`); the real child pid is tracked in `logs/opal_think.pid`.
Starting an already-running managed service stops and replaces it
(self-restart): the old process reports its status, then terminates itself
after the response is sent, and the new process waits for that pid to exit
before binding the port.

## 6. Using the CLI

`opal think ...` and `opal-think ...` are the same CLI; `opal think` shares a
root command (`opal`) with sibling OPAL CLIs (`opal event`, `opal talk`,
`opal listen`) when they are installed alongside it. Run `opal think tree`
(or `--ascii` for a plain-text/log-safe variant) to print the full,
always-current command/option tree.

| Group | Commands | Notes |
|---|---|---|
| *(root)* | `ask`, `chat`, `gui`, `tree` | `ask` = one-shot task + stream + answer; `chat` = REPL session loop |
| `session` | `add`, `list`, `show`, `remove` | `--title`, `--persona` on `add` |
| `model` | `list`, `show` | Read-only discovery |
| `task` | `add`, `list`, `show`, `watch`, `cancel` | `add --detach` returns the id immediately; omit it to await a terminal state |
| `config` | `save`, `load`, `validate`, `setting {list,show,set,remove}` | Settings auto-fetch their ETag |
| `profile` | `list`, `add`, `show`, `update`, `remove`, `activate` | `--in FILE` supplies a whole document; `--shared`/`--module` supply sections |
| `service` | `start`, `stop`, `log` | REST-first with a local-process fallback |

Global options (set before the subcommand) apply to every call:

```bash
opal think --api-url http://127.0.0.1:8080 \
           --token "$OPAL_THINK_API_TOKEN" \
           --timeout 30 \
           --json \
           --opal-transaction-id tx-123 --opal-session-id sess-1 --opal-causation-id task_42 \
           task list
```

`--json` prints the exact REST payload (for `jq`); otherwise the CLI renders
a compact human summary. `ask`, `task add` (without `--detach`), and `task
watch` exit with status `2` when the task's terminal status is not
`completed`, so `&&`/`||` compose naturally in scripts.

```bash
opal think ask "what is 2+2" --model fake:echo        # create + stream + print the answer
TID=$(opal think task add --detach --max-steps 4 --timeout 60 "survey X")
opal think task watch "$TID"                          # follow the SSE stream to a terminal state
opal think task cancel "$TID"                          # cooperative; 409 if already terminal
opal think chat --session-id "$SID"                    # resume an existing session interactively
```

See [the CLI reference](CLI_REFERENCE.md) for every command's full flag list
and defaults, [the cookbook](COOKBOOK.md) for 40 worked recipes (summaries,
triage, checklists, cross-module flows), and [the testing guide](TESTING.md)
for a section-by-section exercise of every command and REST-only behavior.

## 7. Using the REST API directly

Every route lives under `/api/v1/...`; the authoritative shape is
[`openapi/opal_think_v0.7.0.yaml`](../openapi/opal_think_v0.7.0.yaml) (vendored
byte-identical at `src/opal_think/contract/`). A few conventions apply
uniformly across the whole surface:

- **Error envelope.** Every non-2xx response is `{"error": {"code",
  "message", "details"?, "request_id", "transaction_id", "session_id",
  "causation_id"}}` — never a bare message or a framework-default body.
- **Correlation headers.** `X-Opal-Session-Id`, `X-Opal-Transaction-Id`,
  `X-Opal-Causation-Id`, and `X-Opal-Request-Id` are optional 1–128
  character printable-ASCII tokens; malformed values are `422
  invalid_header` *before* routing. The service always echoes back whatever
  valid context it has (minting a fresh `X-Opal-Request-Id` every hop, and a
  `X-Opal-Transaction-Id` when none was supplied).
- **Strong ETags everywhere mutable.** Settings, profiles, and config
  load all use the `If-Match` pattern from [5.5](#55-settings): `428` missing,
  `422` malformed, `412` stale.
- **Idempotency-Key on task creation and cancellation.** See
  [5.1 Tasks](#51-tasks).

```bash
curl -i http://127.0.0.1:8080/api/v1/task/task_missing
# 404 {"error":{"code":"not_found", ...}} plus X-Opal-Request-Id / X-Opal-Transaction-Id

curl -i -X POST http://127.0.0.1:8080/api/v1/task/ -H 'Content-Type: application/json' \
  -H 'Idempotency-Key: demo-1' -d '{"prompt": "hello", "model_id": "fake:echo"}'
# re-POST the identical key+body -> replays the original 202; a different body -> 409
```

## 8. The web SPA

`GET /` serves a dependency-free, single-file SPA with views for Ask, Tasks,
Sessions, Models, Profiles, Config, Settings, and Service — same-origin,
REST-only, no build step. `opal think gui` checks the service is reachable
and opens it in your browser.

- The streaming view uses a fetch-based SSE reader (not the native
  `EventSource`, which cannot send `Authorization` headers), reconciling to a
  REST snapshot on disconnect.
- A bearer token (when auth is enabled) is entered through the **API token**
  button and kept in `sessionStorage` — tab-scoped, never written to
  `localStorage` or placed in a URL. Opening a new tab may prompt for it
  again.
- Because tokens are never ambient browser credentials, cross-site request
  forgery does not apply to authenticated SPA calls.
- The SPA assumes it is served from the service's own origin; it cannot be
  pointed at a different backend (no cross-origin/CORS support).

## 9. Governed actions via OPAL-EVENT

THINK may act on the world only through OPAL-EVENT actions, and only those
explicitly permitted by the `event.action_allowlist` setting (unset or
empty = model-only, no tools advertised at all):

```bash
opal think config setting set event.base_url '"http://127.0.0.1:8081"'
opal think config setting set event.credential_ref '"env:OPAL_EVENT_TOKEN"'   # a reference, never a raw secret
opal think config setting set event.action_allowlist '["gpu_diagnostics"]'
```

- The effective permission is the allowlist **intersected** with whatever
  the configured EVENT credential is scoped to see and execute — tightening
  either side tightens the result.
- When `event.base_url` is unset, THINK runs model-only. When an allowlist
  is set but EVENT is unreachable at discovery time, the task still runs
  model-only, with a visible `action discovery failed` step rather than
  failing outright.
- Every execution is submitted with a stable caller-scoped
  `Idempotency-Key`; an ambiguous admission retries exactly once and returns
  the same durable receipt. The `execution_id` is recorded on the action
  step **before** polling begins, and updated in place to the terminal
  outcome — one call is one durable step record.
- Cancelling or timing out a THINK task does **not** cancel an
  already-admitted EVENT execution (EVENT has no cancel operation); the
  receipt stays retrievable at `GET /api/v1/execution/{execution_id}` and the
  task's step record says so honestly.
- EVENT's own `422` input-schema rejections surface as tool-result errors
  inside the task (not task failures); `dropped`/`timed_out` executions
  come back with an explanatory reason, all visible in `task show` step
  records.

For worked cross-module recipes (LISTEN/LOOK/SAY combined with EVENT
actions) see [the cookbook's cross-OPAL section](COOKBOOK.md#cross-opal-use-cases)
and its [production notes](COOKBOOK.md#production-notes).

## 10. Errors and troubleshooting

| Symptom | Likely cause | Fix |
|---|---|---|
| `503 unavailable` / "no models are configured or enabled" | No provider is enabled and reachable | Enable `providers.fake` for a quick check, or point `providers.ollama.base_url` at a running Ollama and confirm `providers.ollama.enabled` is true |
| `422 invalid_persona` | The `persona` selector has no `persona.<id>.*` binding | Set one (see [5.4](#54-personas)) or drop the `--persona`/`persona` field |
| `409 conflict` on `task add --session-id` | That session already has a queued/running task | Wait for it to finish, or cancel it first |
| `429 rate_limited` on task creation | `task.max_concurrent` active tasks already running | Wait for one to finish, or raise the setting |
| `428 precondition_required` on a settings/profile/config write | Missing `If-Match` | Let the CLI auto-fetch it, or supply `-H "If-Match: $(curl ... | etag)"` |
| `412 precondition_failed` | The ETag you supplied is stale | Re-GET the resource and retry with the fresh ETag |
| `refusing to start ... non-loopback` | Binding to a non-loopback host without `auth.enabled` | Set `auth.enabled: true` and a `token_env` (see [section 4](#4-authentication)) |
| `cannot reach OPAL-THINK API` from the CLI | Service not running, or wrong `OPAL_THINK_API_URL` | `opal think model list` is a cheap reachability probe; check `opal think service log` |
| `port already in use` | Another process (or a previous instance) holds the port | `opal-think-svc --port 8081` or stop the other process; the CLI does not free a port for you |
| Stale/unexpected data | `var/think.db` accumulated state from prior runs | Stop the service, delete `var/think.db`, restart |

For deeper diagnosis, `opal think service log -n 50` tails the managed
service's log, and `opal think --json <command>` always shows the exact REST
payload rather than the human summary.

## 11. Where to go next

- [README.md](../README.md) — architecture overview, REST↔CLI↔SPA parity
  table, and full semantics reference.
- [docs/CLI_REFERENCE.md](CLI_REFERENCE.md) — every `opal think` command,
  option, default, and the REST call it makes.
- [docs/COOKBOOK.md](COOKBOOK.md) — 40 runnable recipes, including
  cross-module flows with OPAL-EVENT, LISTEN, LOOK, and SAY.
- [docs/TESTING.md](TESTING.md) — a sequential, copy-paste walkthrough of
  every command and REST-only behavior, plus how to run the automated test
  suite and coverage reports.
- [docs/DOTENV.md](DOTENV.md) — `.env` precedence, startup behavior, and the
  OPAL-orchestrator subprocess contract.
- [openapi/opal_think_v0.7.0.yaml](../openapi/opal_think_v0.7.0.yaml) — the
  authoritative REST contract.
