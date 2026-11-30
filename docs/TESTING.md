# Testing OPAL-THINK with the CLI

A hands-on walkthrough of the entire service surface using `opal think`
(equivalently `opal-think`). Every command talks to the REST API over HTTP — the
CLI is a client, never a shortcut into internals — so each example exercises
real contract behavior. Examples are POSIX `bash`; swap the `export` syntax for
PowerShell as needed.

The walkthrough is ordered so that each section depends only on what came
before. It uses the bundled deterministic `fake` provider (`fake:echo`), so no
Ollama/OpenAI install or network access is required.

## Table of contents

- [1. Setup and first probes](#1-setup-and-first-probes)
- [2. A deterministic model for testing](#2-a-deterministic-model-for-testing)
- [3. Service management](#3-service-management)
- [4. Settings](#4-settings)
- [5. Persona selectors](#5-persona-selectors)
- [6. Models](#6-models)
- [7. Sessions](#7-sessions)
- [8. Tasks](#8-tasks)
- [9. Streaming (SSE)](#9-streaming-sse)
- [10. ask and chat](#10-ask-and-chat)
- [11. The command tree](#11-the-command-tree)
- [12. Global CLI options and correlation headers](#12-global-cli-options-and-correlation-headers)
- [13. The SPA](#13-the-spa)
- [14. REST-only behaviors the CLI does not wrap](#14-rest-only-behaviors-the-cli-does-not-wrap)
- [15. Authentication](#15-authentication)
- [16. OPAL-EVENT integration](#16-opal-event-integration)
- [17. Automated testing](#17-automated-testing)
- [18. Troubleshooting](#18-troubleshooting)
- [19. Managing the service process](#19-managing-the-service-process)

---

## 1. Setup and first probes

```bash
# Copy: install and start the service (one terminal)
cd opal-think
uv venv && source .venv/bin/activate
uv pip install -e ".[dev]"
opal-think-svc                      # binds 127.0.0.1:8080, SPA at /
```

```bash
# Copy: point the CLI at the service (a second terminal)
export OPAL_THINK_API_URL=http://127.0.0.1:8080

opal think model list                    # proves the service answers REST (empty until section 2)
opal think config setting list           # flat setting map + pending_restart_fields
```

`opal think` and `opal-think` are the same CLI; `opal think ...` shares a root
command with sibling OPAL services when they are installed.

## 2. A deterministic model for testing

By default only the Ollama provider is enabled and pointed at
`http://127.0.0.1:11434`; with no Ollama running the model catalog is empty.
The built-in `fake` provider needs nothing external: `fake:echo`
echoes the last user message, `fake:script` drives scripted evals.

```bash
# Copy: enable the fake provider (dynamic provider keys materialize on first set)
opal think config setting set providers.fake.type '"fake"'
opal think config setting set providers.fake.enabled true
opal think config setting set providers.ollama.enabled false   # optional: skip the dead default

opal think model list               # fake:echo, fake:script
```

## 3. Service management

v0.6.0 retired the health route family (`/api/v1/health*`) and the `info`
command group. Liveness is just "does REST answer": any cheap read works, and
`service` manages the `opal-think-svc` process itself.

```bash
# Copy
opal think model list                    # service answers REST over the model catalog
opal think service start                 # managed background start (see section 19)
opal think service log                   # last log lines of the managed service
```

## 4. Settings

Settings are the portable configuration map. Mutations are guarded by a strong
ETag (`If-Match`); the CLI auto-fetches it. Per-key deletes reset to the
registered default — there is no true deletion.

```bash
# Copy
opal think config setting list                              # flat map + pending_restart_fields
opal think config setting show task.max_concurrent          # value/default/is_default/pending_restart
opal think config setting set task.max_concurrent 8         # values are native JSON
opal think config setting set models.default_id '"fake:echo"'  # strings need quotes
opal think config setting remove task.max_concurrent        # reset to default
```

To exercise the precondition machinery by hand (428 missing, 412 stale):

```bash
# Copy: manual If-Match flow with curl
ETAG=$(curl -fsS -D - -o /dev/null http://127.0.0.1:8080/api/v1/config/setting/task.max_concurrent | tr -d '\r' | awk 'tolower($1) == "etag:" {print $2}')
curl -i -X PUT http://127.0.0.1:8080/api/v1/config/setting/task.max_concurrent \
  -H 'Content-Type: application/json' -H "If-Match: $ETAG" -d '{"value": 8}'
curl -i -X PUT http://127.0.0.1:8080/api/v1/config/setting/task.max_concurrent \
  -H 'Content-Type: application/json' -d '{"value": 9}'        # -> 428 precondition_required
curl -i -X PUT http://127.0.0.1:8080/api/v1/config/setting/task.max_concurrent \
  -H 'Content-Type: application/json' -H 'If-Match: "s999"' -d '{"value": 9}'  # -> 412
```

## 5. Persona selectors

v0.6.0 (kernel `x-opal-persona` v2.0) retired the persona registry: `persona`
is a plain selector string on tasks and sessions — there is no persona CRUD,
no catalog, no CLI `persona` group. Think's interpretation of a selector is
its `persona.<id>.*` binding settings: `model_id` picks the model,
`instructions` becomes a system message, `generation` supplies task defaults.

```bash
# Copy: bind a selector, then use it
opal think config setting set persona.amy.model_id '"fake:echo"'
opal think config setting set persona.amy.instructions '"Answer like a drill sergeant."'
opal think config setting set persona.amy.generation '{"max_steps": 4, "timeout_seconds": 300}'

opal think ask "status report" --persona amy
opal think session add --title demo --persona amy     # session default persona
```

Select it per task (`persona` on POST /task/, `--persona` on `ask`/`task add`)
or as a session default (`persona` on POST /session/, `--persona` on
`session add`). Per-field precedence: explicit request field > persona binding
> profile > service default. A selector with no configured binding is
unsupported -> 422 `invalid_persona`. `Task.persona` on the wire is just the
selector string.

## 6. Models

Models are discovered from configured providers, never installed through the
API. IDs are opaque `provider:name` strings.

```bash
# Copy
opal think model list                     # id / provider / available / ctx / capabilities
opal think model show fake:echo           # full capability record for one model
opal think model show nope:model          # -> 404 error envelope
```

## 7. Sessions

Sessions are optional durable conversation containers. Removing one also
removes its retained task history — and is refused (409) while a task is
active.

```bash
# Copy
SID=$(opal think session add --title "demo" | awk '{print $2}')
opal think session list                   # newest-updated first; use --limit to bound results
opal think session show "$SID"            # metadata + task_count
opal think session remove "$SID"          # 204; 409 if tasks are queued/running
```

## 8. Tasks

Tasks are the unit of work. `task add` waits for a terminal state by
default; `--detach` returns the durable id immediately.

```bash
# Copy
TID=$(opal think task add "say hello" --model fake:echo --detach)
opal think task show "$TID"               # status, answer, bounded step list
opal think task list                      # retained tasks, newest first
opal think task list --status completed --session-id "$SID"
opal think task cancel "$TID"             # cooperative cancel; 409 on terminal tasks
```

Useful constraints to probe: unknown `session_id` -> 404; a second active task
in the same session -> 409; more than `task.max_concurrent` active tasks ->
429; `max_steps`/`timeout_seconds` bounds -> 422.

## 9. Streaming (SSE)

`watch` follows the task's Server-Sent Events stream to its terminal event and
then shows the authoritative snapshot.

```bash
# Copy
TID=$(opal think task add "count to three" --model fake:echo --detach)
opal think task watch "$TID"              # live task.output/task.action frames, then snapshot
```

`watch` on an already-terminal task prints the stored result immediately — the
stream replays a terminal snapshot for late connects.

## 10. ask and chat

```bash
# Copy
opal think ask "what is 2+2" --model fake:echo     # create + stream + answer ("echo: what is 2+2")
opal think ask "no stream" --no-stream             # poll instead of SSE
opal think chat                                    # creates a session, loops: each turn is a task
opal think chat --session-id "$SID"                # resume an existing session
```

Exit codes: `ask`/`task add`/`task watch` return 2 when the task finishes
non-`completed`, so `&&`/`||` work in scripts.

## 11. The command tree

```bash
# Copy
opal think tree              # rooted ASCII tree of every command, option, and argument
```

## 12. Global CLI options and correlation headers

Root options go before the subcommand:

```bash
# Copy
opal think --json task list                                  # exact API payload for jq piping
opal think --api-url http://127.0.0.1:8080 model list        # override OPAL_THINK_API_URL
opal think --token secret123 model list                      # bearer token (or OPAL_THINK_API_TOKEN)
opal think --timeout 5 model list                            # client timeout seconds
opal think --opal-transaction-id tx-demo --opal-session-id sess-1 \
    --opal-causation-id task_42 task add "hello" --detach # propagate X-Opal-* context
```

The service echoes `X-Opal-Session-Id`, `X-Opal-Transaction-Id`,
`X-Opal-Request-Id`, and `X-Opal-Causation-Id` on every response (`curl -i` to
see them); a transaction id is minted when the request lacks one.

## 13. The SPA

```bash
# Copy
opal think gui                  # opens the SPA in your browser (checks the service is up first)
```

Or open <http://127.0.0.1:8080/> directly — a dependency-free single-file UI covering Ask,
Tasks, Sessions, Models, Profiles, Config, Settings (including ETag-guarded
edits), and Service. Ask loads the available models and retained sessions on
page load. The token button stores a bearer token in `sessionStorage`; opening
another tab may require entering it again.

## 14. REST-only behaviors the CLI does not wrap

A few contract behaviors are only visible at the HTTP boundary.

```bash
# Copy: Idempotency-Key replay (POST /api/v1/task/)
curl -i -X POST http://127.0.0.1:8080/api/v1/task/ -H 'Content-Type: application/json' \
  -H 'Idempotency-Key: demo-1' -d '{"prompt": "hello", "model_id": "fake:echo"}'
# Re-POST the exact same key+body -> the original 202 task record (replay).
# Same key with a different body -> 409 conflict.
```

```bash
# Copy: correlation headers + OpalError envelope on every response
curl -i http://127.0.0.1:8080/api/v1/task/task_missing
# -> 404 {"error":{"code":"not_found","message":...,"request_id":...,"transaction_id":...}}
#    plus X-Opal-Request-Id / X-Opal-Transaction-Id headers
```

## 15. Authentication

Loopback binds (the default) may run unauthenticated. Non-loopback binds
refuse to start without bearer auth:

```bash
# Copy: run an isolated auth-enabled instance
AUTH_DIR=$(mktemp -d)
cat > "$AUTH_DIR/think-auth.yaml" <<'EOF'
server: {host: 127.0.0.1, port: 8081}
auth: {enabled: true, token_env: OPAL_THINK_API_TOKEN}
EOF
read -rsp 'Set a disposable test token: ' OPAL_THINK_API_TOKEN; echo
export OPAL_THINK_API_TOKEN
OPAL_THINK_DB_PATH="$AUTH_DIR/think.db" OPAL_THINK_PID_FILE="$AUTH_DIR/think.pid" \
  opal-think-svc --no-env-file --config "$AUTH_DIR/think-auth.yaml"
```

```bash
# Copy: from a second terminal
curl -i http://127.0.0.1:8081/api/v1/model/            # -> 401 unauthorized envelope
read -rsp 'Enter the same test token: ' OPAL_THINK_API_TOKEN; echo
export OPAL_THINK_API_TOKEN
opal think --no-env-file --api-url http://127.0.0.1:8081 model list
```

## 16. OPAL-EVENT integration

THINK may act on the world only through OPAL-EVENT actions, and only those
explicitly permitted by `event.action_allowlist` (null/empty = model-only).
Verified against EVENT 1.7.1, where THINK's credential is an `execute`-scoped
named principal — optionally narrowed with `actions` and `own_receipts_only` —
granting `actions:read` + `actions:execute` + `executions:read` and nothing
more (administration, rules, settings, publish are denied):

```bash
# Copy
opal think config setting set event.base_url '"http://127.0.0.1:8080"'
opal think config setting set event.credential_ref '"env:OPAL_EVENT_TOKEN"'   # secret *reference*
opal think config setting set event.action_allowlist '["gpu_diagnostics"]'   # explicit permission
opal think ask "run gpu_diagnostics" --model <a tool-capable model>
```

When `event.base_url` is unset, THINK runs model-only (no tool calls); when an
allowlist is set but EVENT is unreachable at discovery, the task continues
model-only with a visible `action discovery failed` step. Executions are
submitted with a stable caller-scoped `Idempotency-Key` (`task:call`), so an
ambiguous admission retries once and returns the same receipt; the
`execution_id` persists on the action step before polling and updates in place
to the terminal outcome. Cancelling or timing out a task does **not** cancel
the admitted EVENT execution — EVENT has no cancel operation; the receipt
remains retrievable at `GET /api/v1/execution/{execution_id}`. EVENT's
422 input-schema rejections surface as tool-result errors inside the task, and
`dropped`/`timed_out` executions come back with explanatory reasons — all
visible in `task show` step records.

`tests/integration/test_local_event_boundary.py` boots a real EVENT on
loopback when a sibling checkout is available (`OPAL_EVENT_REPO`, default
`../opal-event`) and verifies scoped auth, keyed-retry single admission, the
chain-depth bound, and a watcher observing `task.completed`.

## 17. Automated testing

From the repository root in an active virtual environment, install the `dev`
extra. CI runs lint and the deterministic suite without external services.
Use Node.js to include the SPA JavaScript syntax check; pytest reports a skip
when `node` is absent.

```bash
python -m pip install -e ".[dev]"
ruff check .
python -m pytest -q -rs
bash scripts/verify.sh         # lint + suite with VERIFY PASS/FAIL
```

For a full local run with browser smoke, install Playwright and its Chromium
build, then enable the browser tests in the same shell you use for pytest:

```bash
python -m pip install playwright
python -m playwright install chromium
export OPAL_THINK_BROWSER=1    # PowerShell: $env:OPAL_THINK_BROWSER = '1'
```

Then run the suite under coverage and generate reports:

```bash
python -m coverage run -m pytest -q -rs --junitxml=var/regression-tests.xml
python -m coverage report -m
python -m coverage html -d var/coverage-html
python -m coverage json -o var/coverage.json
python scripts/run_evals.py var/eval-report.json
```

Reports go under `var/`; raw coverage data goes to `.coverage.local`. Coverage
measures Python statements and branches in `opal_think`, not JavaScript or
external service processes. Chromium smoke exercises the actual SPA against a
local service with a fake model. See [the progress log](../PROGRESS.md) for
measured results.

Keep `OPAL_THINK_LIVE_*` variables unset for a local-only run. Basic Ollama
smoke uses `OPAL_THINK_LIVE_OLLAMA`; tool tests and the live eval also require
`OPAL_THINK_LIVE_MODEL`. OpenAI-compatible smoke requires
`OPAL_THINK_LIVE_OPENAI`, `OPAL_THINK_LIVE_OPENAI_MODEL`, and the credential
named by `OPAL_THINK_LIVE_OPENAI_KEY` (default: `OPENAI_API_KEY`). Real
THINK↔EVENT interop requires `OPAL_THINK_LIVE_EVENT`, the Ollama URL and
model, and the execute-scoped credential. The sibling EVENT boundary test
auto-detects a configured checkout as described in section 16.

## 18. Troubleshooting

- **`no models are configured or enabled` / 503** — no usable model: enable the fake
  provider (section 2) or start Ollama; `model list` shows what is reachable.
- **`invalid_persona` 422** — the `persona` selector has no `persona.<id>.*`
  binding configured; set one (section 5) or drop the selector.
- **`refusing to start ... non-loopback`** — non-loopback binds require
  `auth.enabled`; see section 15.
- **`cannot reach OPAL-THINK API`** — service down or wrong
  `OPAL_THINK_API_URL`; `opal think model list` is a cheap probe.
- **`port already in use`** — rebind: `opal-think-svc --port 8081` (or
  `OPAL_THINK_PORT`).
- **412 on a mutation** — the configuration changed since your ETag was read;
  re-read and retry (the CLI auto-fetches, so this mostly hits raw-curl flows).
- **State** — everything persists in SQLite at `var/think.db`; delete it (with
  the service stopped) for a clean slate.

## 19. Managing the service process

`opal think service` runs `opal-think-svc` in the background without keeping a
terminal attached. Output overwrites `logs/opal_think.log` on each start; the
child pid is tracked in `logs/opal_think.pid`.

```bash
# Copy
opal think service start            # launch the service in the background
opal think service start            # again -> stops the running service, then replaces it
opal think service log              # last 10 log lines
opal think service stop             # SIGTERM via the pidfile
```

The CLI calls the service API first and falls back to local process management
if it cannot connect. It does not free a port held by an unrelated process.
Choose a free port if there is a bind conflict. For a local cold start,
`--config` selects a YAML config (or `OPAL_THINK_CONFIG`); use `--append` to
preserve the existing log. `logs/` is gitignored.
