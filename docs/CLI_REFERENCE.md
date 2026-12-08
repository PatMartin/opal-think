# OPAL-THINK CLI Reference

`opal think ...` (equivalently `opal-think ...`) is a thin Typer client over
the OPAL-THINK REST API — every command issues one or more HTTP calls and
prints the result; none reads the database or calls a model provider
directly. This page is a complete, flag-by-flag reference generated from the
live `--help` output and [`src/opal_think/cli/main.py`](../src/opal_think/cli/main.py).
For task-oriented walkthroughs see [the user guide](USER_GUIDE.md) and
[the cookbook](COOKBOOK.md); for a one-screen summary run `opal think tree`.

## Table of contents

- [Entry points](#entry-points)
- [Global options](#global-options)
- [Output modes and exit codes](#output-modes-and-exit-codes)
- [Root commands: `ask`, `chat`, `gui`, `tree`](#root-commands-ask-chat-gui-tree)
- [`session`](#session)
- [`model`](#model)
- [`task`](#task)
- [`config` and `config setting`](#config-and-config-setting)
- [`profile`](#profile)
- [`service`](#service)
- [Appendix: full command tree](#appendix-full-command-tree)

## Entry points

```bash
opal think <command>        # `think` subcommand of the shared `opal` root
opal-think <command>        # identical standalone entry point
```

`opal` is the shared root command for the OPAL suite: when sibling CLIs
(`opal-event`, `opal-talk`, `opal-listen`) are installed alongside
OPAL-THINK, they register as `opal event`, `opal talk`, and `opal listen`
respectively. `opal-think` is a dedicated entry point for environments that
install only this package.

## Global options

These options belong to the `opal think` callback and must appear **before**
the subcommand name. They configure how the CLI talks to the service, not
what it asks for.

| Option | Type / default | Environment variable | Description |
|---|---|---|---|
| `--api-url` | string, default `http://127.0.0.1:8080` | `OPAL_THINK_API_URL` | REST API base URL |
| `--token` | string, default none | `OPAL_THINK_API_TOKEN` | Bearer token sent as `Authorization: Bearer <token>` |
| `--json` | flag, default off | — | Print the exact REST JSON payload instead of a human summary |
| `--timeout` | float, default `30.0` | — | HTTP client timeout in seconds |
| `--opal-session-id` | string, default none | `OPAL_SESSION_ID` | `X-Opal-Session-Id` sent with every request |
| `--opal-transaction-id` | string, default none | `OPAL_TRANSACTION_ID` | `X-Opal-Transaction-Id` sent with every request |
| `--opal-causation-id` | string, default none | `OPAL_CAUSATION_ID` | `X-Opal-Causation-Id` sent with every request |
| `--env-file` | string, default none | — | Load this dotenv file instead of `./.env` |
| `--no-env-file` | flag, default off | — | Disable dotenv loading and `.env` initialization |

`--env-file` and `--no-env-file` are mutually exclusive (see
[docs/DOTENV.md](DOTENV.md)). Explicit flags always win over their
environment-variable equivalents.

```bash
opal think --api-url http://127.0.0.1:8081 --token secret123 --timeout 5 \
           --opal-transaction-id tx-demo --json \
           task list
```

## Output modes and exit codes

- **Human mode (default).** Compact, readable text; object/array payloads
  fall back to pretty-printed JSON when no dedicated renderer exists for
  that shape.
- **`--json` mode.** The literal REST response body, via
  `json.dumps(..., indent=2, default=str)` — safe to pipe into `jq`.
- **Exit codes.** Every command exits `1` on an HTTP/transport error
  (`ApiCallError`, printed as `error: ...` on stderr). `ask`, `task add`
  (without `--detach`), and `task watch` additionally exit **`2`** when the
  task's terminal status is not `completed`, so `&&`/`||` compose naturally:

  ```bash
  opal think ask "ping" --model fake:echo && echo "task completed"
  ```

## Root commands: `ask`, `chat`, `gui`, `tree`

### `ask`

```text
opal think ask [OPTIONS] PROMPT
```

Stateless one-shot: creates one task, streams it, and prints the answer —
equivalent to `task add` followed by `task watch`. No session is created
unless `--session-id` names an existing one.

| Argument / option | Description |
|---|---|
| `PROMPT` (required) | The task prompt |
| `--model TEXT` | Model id, e.g. `ollama:llama3.2` |
| `--session-id TEXT` | Existing session id to serialize this task into |
| `--persona TEXT` | Persona selector (`persona.<id>.*` bindings apply) |
| `--stream / --no-stream` | Stream output live (default: `--stream`) |

```bash
opal think ask "what is 2+2" --model fake:echo
opal think ask "no stream" --no-stream
```

### `chat`

```text
opal think chat [OPTIONS]
```

Interactive REPL: creates a session when `--session-id` is not supplied,
then submits one task per turn bound to that session so turns share
context. Type `exit`, `quit`, or press Ctrl-D to end the loop.

| Option | Description |
|---|---|
| `--model TEXT` | Model id applied to every turn |
| `--session-id TEXT` | Resume an existing session instead of creating one |
| `--persona TEXT` | Persona selector for the session's tasks |
| `--stream / --no-stream` | Stream each turn live (default: `--stream`) |

```bash
opal think chat                        # starts a new session
opal think chat --session-id session_123   # resumes one
```

A turn that ends in a non-`completed` status prints `(turn ended: <status>)`
to stderr but keeps the REPL alive; a request-level failure prints `turn
failed: ...` and also keeps it alive.

### `gui`

```text
opal think gui
```

Checks that the service answers `GET /api/v1/config/setting/` (a 2-second
reachability probe) and opens the SPA's base URL in your default browser.
Exits `1` with a hint to run `opal think service start` if the service is
unreachable.

### `tree`

```text
opal think tree [--ascii]
```

Prints the complete command/option tree. Without `--ascii` it renders a
colored Unicode tree via `rich` (required options in yellow, optional ones
dimmed); `--ascii` renders the same structure as plain, color-free text
safe for logs and pipes. See the [appendix](#appendix-full-command-tree) for
current output.

## `session`

Optional durable conversation context containers. REST: `/api/v1/session/`.

| Command | Usage | Options | REST call |
|---|---|---|---|
| `add` | `opal think session add [OPTIONS]` | `--title TEXT` (optional label), `--persona TEXT` (default persona for this session's tasks) | `POST /api/v1/session/` |
| `list` | `opal think session list [OPTIONS]` | `--limit INT` (1–200, default 50) | `GET /api/v1/session/` |
| `show` | `opal think session show SESSION_ID` | — | `GET /api/v1/session/{id}` |
| `remove` | `opal think session remove SESSION_ID` | — | `DELETE /api/v1/session/{id}` (409 while tasks are active) |

```bash
SID=$(opal think session add --title demo | awk '/session_id:/ {print $2}')
opal think session list --limit 10
opal think session show "$SID"
opal think session remove "$SID"
```

## `model`

Read-only discovery across configured providers. REST: `/api/v1/model/`.

| Command | Usage | REST call |
|---|---|---|
| `list` | `opal think model list` | `GET /api/v1/model/` |
| `show` | `opal think model show MODEL_ID` | `GET /api/v1/model/{id}` |

```bash
opal think model list
opal think model show ollama:llama3.2
```

`model list` prints `no models discovered (all configured providers
unreachable or none enabled)` to stderr (without failing) when the catalog
is empty; `show` on an unknown or malformed id (missing the
`provider:name` separator) is `404`.

## `task`

Task lifecycle. REST: `/api/v1/task/`. `task create` is a hidden alias of
`task add` (same behavior, omitted from `--help`).

### `task add`

```text
opal think task add [OPTIONS] PROMPT
```

| Option | Description |
|---|---|
| `--model TEXT` | Model id, e.g. `ollama:llama3.2` |
| `--session-id TEXT` | Existing session to serialize into |
| `--persona TEXT` | Persona selector (`persona.<id>.*` bindings apply) |
| `--max-steps INT` | 1–100; clamped server-side to `task.max_steps_limit` |
| `--timeout INT` | Task deadline in seconds, 1–3600; clamped to `task.timeout_limit_seconds` |
| `--detach` | Print the task id immediately instead of awaiting a terminal state |

Without `--detach`, the CLI polls `GET /api/v1/task/{id}` every 0.5s (up to
the effective timeout, default wait 300s) until the task reaches a terminal
status, then prints it and exits `2` unless `completed`.

```bash
opal think task add "say hello" --model fake:echo --detach
opal think task add --max-steps 4 --timeout 60 "survey X"   # waits for completion
```

### `task list`

```text
opal think task list [OPTIONS]
```

| Option | Description |
|---|---|
| `--status TEXT` | One of `queued \| running \| completed \| failed \| cancelled \| timed_out` |
| `--session-id TEXT` | Restrict to one session |
| `--limit INT` | 1–200, default 50 |

```bash
opal think task list --status failed --limit 50
opal think task list --session-id "$SID"
```

### `task show`

```text
opal think task show TASK_ID
```

Prints the authoritative snapshot: `status`, `model_id`, `steps_completed`,
the `answer` when present, and the `error` (code + message) when terminal
and unsuccessful. `GET /api/v1/task/{id}`; `404` for an unknown id.

### `task watch`

```text
opal think task watch TASK_ID
```

Follows `GET /api/v1/task/{id}/stream` (Server-Sent Events) until a
terminal event, printing `task.output` text as it streams and
`[action: <id>]` markers for `task.action` frames, then fetches and prints
the final snapshot. Connecting to an already-terminal task returns its
stored snapshot immediately (no replay of earlier live frames). Exits `2`
when the final status is not `completed`.

### `task cancel`

```text
opal think task cancel TASK_ID
```

`POST /api/v1/task/{id}/cancel` — requests cooperative cancellation; `409`
if the task is already terminal. Does not roll back an already-submitted
OPAL-EVENT action (EVENT exposes no cancel operation).

```bash
opal think task cancel task_123
opal think task show task_123
```

## `config` and `config setting`

Portable configuration resources. REST: `/api/v1/config/*` and
`/api/v1/config/setting/*`.

### `config save` / `config load` / `config validate`

| Command | Usage | Options | Behavior |
|---|---|---|---|
| `save` | `opal think config save [OPTIONS]` | `--out FILE` | Without `--out`, atomically (re)writes the managed snapshot server-side and prints it; with `--out`, writes the snapshot JSON to `FILE` instead (`destination: response`, no server-side write) |
| `load` | `opal think config load [OPTIONS]` | `--in FILE`, `--if-match TEXT` | Atomically replaces the **entire** live configuration from `FILE`, or from the managed snapshot when `--in` is omitted (`404` if none was ever saved); auto-fetches the config ETag unless `--if-match` is given |
| `validate` | `opal think config validate [OPTIONS]` | `--in FILE` | Non-mutating structural/semantic check of `FILE`, or of the live configuration when `--in` is omitted; exits `1` when `valid` is `false` |

```bash
opal think config save --out backup.json
opal think config validate --in backup.json
opal think config load --in backup.json
```

### `config setting`

| Command | Usage | Options | REST call |
|---|---|---|---|
| `list` | `opal think config setting list` | — | `GET /api/v1/config/setting/` plus one `GET` per key for the `SettingRead` record (`source`/`pending_restart`/warnings) in human mode |
| `show` | `opal think config setting show KEY` | — | `GET /api/v1/config/setting/{key}` |
| `set` | `opal think config setting set KEY VALUE` | `--if-match TEXT` | `PUT /api/v1/config/setting/{key}` |
| `remove` | `opal think config setting remove KEY` | `--if-match TEXT` | `DELETE /api/v1/config/setting/{key}` (resets to the registered default) |

`VALUE` is parsed as native JSON first (so unquoted `8`, `true`, `null`,
`["a","b"]`, and `{"max_steps": 4}` all work); a value that fails to parse
as JSON falls back to a plain string. Quote JSON strings explicitly:

```bash
opal think config setting list
opal think config setting show task.max_concurrent
opal think config setting set task.max_concurrent 8
opal think config setting set models.default_id '"fake:echo"'
opal think config setting set event.action_allowlist '["gpu_diagnostics"]'
opal think config setting remove task.max_concurrent
```

`--if-match` is optional on `set`/`remove`; omitted, the CLI auto-fetches
the key's current ETag first. The REST layer enforces the usual strong-ETag
rules regardless: `428` missing, `422` malformed, `412` stale, `404`
unknown key.

The collection response is the flat kernel `OpalSettingsMap` — registered
keys to *effective* values only. Single-key responses carry the full
`SettingRead` record: `value` (effective), `configured_value` (persisted),
`default`, `has_override`, `is_default`, `source`
(`default`/`persisted`/`dotenv`/`environment`), `restart_required`,
`pending_restart`, `updated_at`, `warnings`.

Effective values may be overlaid — never persisted — by deployment
environment variables of the form `OPAL_THINK_<SECTION>__<FIELD>` (the
setting key uppercased, `.` → `__`, `-` → `_`), e.g.
`OPAL_THINK_TASK__MAX_CONCURRENT` or
`OPAL_THINK_PROVIDERS__OLLAMA__BASE_URL`. Values parse as JSON first, then
as strings; an invalid overlay is ignored and reported as a warning on the
setting record.

## `profile`

Namespaced profiles (shared section + per-service module compartments).
REST: `/api/v1/profile/*`. All mutating commands accept `--if-match` and
auto-fetch the shared configuration ETag when it is omitted.

| Command | Usage | Key options |
|---|---|---|
| `list` | `opal think profile list` | — (complete bounded catalog; no pagination) |
| `add` | `opal think profile add [OPTIONS]` | `--in FILE` (whole document) **or** `--name`, `--description`, `--is-active/--no-is-active`, `--shared FILE`, `--module FILE`, `--id TEXT` |
| `show` | `opal think profile show PROFILE_ID` | — |
| `update` | `opal think profile update PROFILE_ID [OPTIONS]` | Same field options as `add`, applied as a partial patch |
| `remove` | `opal think profile remove PROFILE_ID` | — (`409` while it is the active profile) |
| `activate` | `opal think profile activate PROFILE_ID` | — (local selection only; see below) |

`--in` is **exclusive** with the individual field options (`--name`,
`--description`, `--is-active`, `--shared`, `--module`) — combining them is
a usage error (exit `2`). `--shared FILE` and `--module FILE` each read a
YAML/JSON object file: `--shared` feeds the (currently closed, empty)
`shared` section, and `--module` feeds this service's own `opal-think`
compartment — which is also a closed, empty schema, so **activating a
profile changes no live settings**; it only flips which profile is marked
`is_active`.

```bash
opal think profile add --name "demo" --is-active
opal think profile list
opal think profile show demo
opal think profile update demo --description "updated"
opal think profile activate demo
opal think profile remove demo
```

## `service`

Managed `opal-think-svc` process lifecycle. Calls the REST
`/api/v1/service/*` routes first (so a remote service can manage itself);
when the API is unreachable, each command falls back to local
pidfile/log bookkeeping — the fallback path is what lets `service start`
cold-start a service that isn't running yet.

| Command | Usage | Options | Notes |
|---|---|---|---|
| `start` | `opal think service start [OPTIONS]` | `--config TEXT` (YAML file, env `OPAL_THINK_CONFIG`; local-fallback only), `--append` (append instead of truncate the log) | Starting an already-running managed service stops and replaces it (self-restart) |
| `stop` | `opal think service stop` | — | Not an error when nothing is running |
| `log` | `opal think service log [OPTIONS]` | `--lines / -n INT` (1–1000, default 10) | Tails `logs/opal_think.log` |

```bash
opal think service start
opal think service start            # again -> stops the running instance, then replaces it
opal think service log -n 50
opal think service stop
```

Output goes to `logs/opal_think.log` (gitignored); the real child pid is
tracked in `logs/opal_think.pid`.

## Appendix: full command tree

Generated by `opal think tree --ascii` against the current CLI (regenerate
locally if this drifts — it is always authoritative over this listing):

```text
opal-think [--api-url] [--token] [--json] [--timeout] [--opal-session-id] [--opal-transaction-id] [--opal-causation-id] [--env-file] [--no-env-file]
|-- gui
|-- ask prompt [--model] [--session-id] [--persona] [--stream]
|-- chat [--model] [--session-id] [--persona] [--stream]
|-- tree [--ascii]
|-- session
|   |-- add [--title] [--persona]
|   |-- list [--limit]
|   |-- show session_id
|   `-- remove session_id
|-- model
|   |-- list
|   `-- show model_id
|-- task
|   |-- add prompt [--model] [--session-id] [--persona] [--max-steps] [--timeout] [--detach]
|   |-- list [--status] [--session-id] [--limit]
|   |-- show task_id
|   |-- watch task_id
|   `-- cancel task_id
|-- config
|   |-- save [--out]
|   |-- load [--in] [--if-match]
|   |-- validate [--in]
|   `-- setting
|       |-- list
|       |-- show key
|       |-- set key value [--if-match]
|       `-- remove key [--if-match]
|-- profile
|   |-- list
|   |-- add [--in] [--name] [--description] [--is-active] [--shared] [--module] [--id] [--if-match]
|   |-- show profile_id
|   |-- update profile_id [--in] [--name] [--description] [--is-active] [--shared] [--module] [--if-match]
|   |-- remove profile_id [--if-match]
|   `-- activate profile_id [--if-match]
`-- service
    |-- start [--config] [--append]
    |-- stop
    `-- log [--lines]
```

(`task create`, a hidden alias of `task add`, is intentionally omitted from
this tree since it is hidden from `--help` too.)
