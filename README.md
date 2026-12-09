# Wordgame

A Flask API for an asynchronous word game. Currently implemented:

| Endpoint | Behavior |
| --- | --- |
| `GET /api/health` | Return HTTP 200 and `{"status":"ok"}`. |
| `POST /api/games` | Create a waiting game and assign seat one to the caller's session. Create a session if needed, or reuse an unexpired session. Return HTTP 201 with `game_id`, `status`, `seat`, and a private `invite_code`. |
| `POST /api/games/join` | Redeem an invite, assign seat two to the caller's session, and mark the game ready. Return HTTP 200 with `game_id`, `status`, and `seat`. |

Reading a game is not implemented yet.
The creation response includes a `Location` header for the future game resource;
its GET endpoint is not implemented yet.

Every created game receives an independent invite code, including when the
caller reuses a session. The response returns the original code; SQLite stores
only its SHA-256 hash in `game_invites`. Each row represents an outstanding
invitation, with at most one invitation per game. Invites have no automatic
expiry in this increment. Keep the code from the creation response: recovery
and replacement are not implemented. If the response is lost after creation,
creating another game leaves the first game stored and unused.

## Join a game

Send the code from the creation response in a JSON request body:

```http
POST /api/games/join
Content-Type: application/json

{"invite_code":"<code from creation>"}
```

Only `application/json` is accepted; media-type parameters such as
`charset=utf-8` are allowed. The entire request body can be up to 8192 bytes
(8 KiB). The body must be an object with an `invite_code` string containing
1-128 ASCII letters, digits, underscores, or hyphens. Codes are case-sensitive
and are not trimmed or otherwise normalized. Additional JSON fields are ignored.

Joining reuses an unexpired browser session or creates one on success. The
transaction saves any new session, assigns seat two, marks the game ready, and
deletes the outstanding invite together. The creator cannot take a second seat;
a rejected self-join leaves the invite usable by a friend. Failed joins leave
the stored data and browser cookie unchanged. Two competing callers cannot both
redeem the same invite.

Successful JSON contains only `game_id`, `status` (`ready`), and `seat` (`2`).
The session credential is carried only in the cookie. Keep both players' cookies
to retain their identities across requests and application restarts.

Errors produced by the game handlers and their shared origin check contain
`errorCode` and a safe, caller-facing `message`, for example:

```json
{"errorCode":"GI-001","message":"This invitation is unavailable."}
```

| HTTP status | Error code | Meaning |
| --- | --- | --- |
| 400 | `RQ-001` | Invalid JSON, request body, or invite-code format. |
| 415 | `RQ-002` | Unsupported content type. |
| 413 | `RQ-003` | Join request body exceeds 8192 bytes. |
| 403 | `SC-001` | Request origin is not allowed. |
| 404 | `GI-001` | Invitation unavailable, including a code already redeemed. |
| 409 | `GI-002` | This session already has a seat in the game. |
| 503 | `ST-001` | Storage temporarily busy; `Retry-After: 1` asks the caller to retry. |
| 500 | `ST-002` | Storage failure; technical details are logged rather than returned. |

Prefixes identify request (`RQ`), security (`SC`), game invitation (`GI`), and
storage (`ST`) errors. Numbers increase within each category, and assigned codes
keep their meaning. Clients should use the code and HTTP status rather than
interpreting message text. The same storage codes and messages apply to creation
and joining; the origin check applies to both endpoints. Existing creation and
origin-check errors now use this shape instead of the previous `error` field,
while retaining their HTTP statuses. Framework responses for unmatched routes
and unsupported methods retain Flask's default format.

Repeating a successful join returns `404` even for the successful caller,
because the invite was deleted. If the first response carrying a new session
cookie is lost, resubmitting the code cannot recover that identity. Recovery and
repeat-success responses are not implemented. Existing session-expiry and
browser-origin policy questions remain unresolved; see `OPEN-QUESTIONS.md`.

## Run locally on Windows

Open PowerShell in this project directory. For the first setup:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
```

The `.venv` directory holds this project's Python environment and installed
packages. Git ignores it; recreate it using these commands on another computer.

For local HTTP development, explicitly disable the HTTPS-only cookie:

```powershell
$env:WORDGAME_COOKIE_SECURE = "false"
.\.venv\Scripts\python.exe -m flask --app startup:create_app run
```

Keep that terminal open and visit <http://127.0.0.1:5000/api/health> in a browser.
You should see `{"status":"ok"}`. Stop the app with Ctrl+C in its terminal.

To check the response from a second PowerShell terminal:

```powershell
Invoke-WebRequest http://127.0.0.1:5000/api/health | Select-Object StatusCode, Content
```

If port 5000 is already in use, add `--port 5001` to the start command and use
port 5001 in the browser URL and check command.

## Run tests

With the development dependencies installed, run these commands from the project
directory to execute all tests and report line and branch coverage:

```powershell
.\.venv\Scripts\python.exe -m coverage run -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -m coverage report
```

The local coverage configuration requires 100% coverage for `app`, `startup`,
`api`, `application`, and `infrastructure`, with no project-specific exclusions.
If Python reports `No module named 'coverage'`, install `requirements-dev.txt`
using the setup command above.

Tests use Python's built-in `unittest` and `unittest.mock`:

- `tests/unit` tests application and HTTP behavior with supplied mocks, without
  creating SQLite databases.
- `tests/integration` uses real temporary SQLite databases to test persistence,
  rollback, restart, and concurrency.
- `tests/test_health.py` tests the health endpoint with an injected mock.

To run either group separately:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests/unit -v
.\.venv\Scripts\python.exe -m unittest discover -s tests/integration -v
```

The [CI workflow](.github/workflows/ci.yml) runs on pull requests to `main`.
It installs `requirements.txt`, runs all tests with `unittest`, and builds the
Docker image if tests pass. It does not currently measure or enforce coverage.

## Application structure

- `api/create_game_handler.py` and `api/join_game_handler.py` contain the HTTP
  handlers registered by `api/games_blueprint.py`. `api/session_cookie.py`
  applies their shared cookie settings.
- `application/create_game.py` handles game creation, first-seat assignment,
  and invite generation and hashing. `application/join_game.py` coordinates
  invite redemption. `application/session_identity.py` recognizes or prepares
  a browser session without saving it; each game operation controls persistence.
- `application/game_storage.py` and `application/creation_dependencies.py`
  define the storage, clock, and identifier-generator contracts.
- `infrastructure/` provides SQLite storage and the system implementations of
  those contracts. Creation and invite redemption each use one transaction.
- `startup.py` constructs the dependencies and supplies them to the Flask
  application factory in `app.py`.

The application service receives its dependencies through its constructor;
it does not select a database implementation.

## Configuration and data

| Setting | Default / purpose |
| --- | --- |
| `WORDGAME_DATABASE` | `instance/wordgame.sqlite3` locally; `/data/wordgame.sqlite3` in Docker. |
| `WORDGAME_COOKIE_SECURE` | `true`; only `true` or `false` is accepted. Use `false` solely for local HTTP. |
| `WORDGAME_PUBLIC_ORIGIN` | Optional public origin such as `https://wordgame.example`, without a trailing slash or path. Set this behind an HTTPS reverse proxy so browser Origin checks use the external URL. |

The [security design](WORDGAME-DESIGN.md#security-design) explains session tokens,
origin checks, response caching, and cookie settings. Sessions currently have a
fixed 90-day lifetime. Continued access after expiry and record cleanup remain
[open questions](OPEN-QUESTIONS.md#session-expiry-and-continued-access-to-games).

Startup creates new databases at schema version 2. Existing version-1 databases
are upgraded automatically in a transaction: startup adds `game_invites`, retains
the existing sessions, games, and seats, then records version 2. Existing games
are retained without invites; the upgrade does not generate or deliver codes for
them. Further starts leave version-2 databases unchanged. Other schema versions,
including archived prototype databases, are not supported.

Back up an existing database before deploying the upgrade. The version-1
application cannot open version-2 databases, so reverting the application also
requires restoring its matching database backup. To inspect the schema version
in SQLite, run `PRAGMA user_version;`; after a successful upgrade it returns `2`.

## Run locally with Docker

Build the image from the project directory:

```powershell
docker build -t wordgame:local .
```

Create a local data directory, then start a container. The bind mount keeps
database files in `data` on your computer. The cookie setting allows local HTTP:

```powershell
New-Item -ItemType Directory -Force .\data | Out-Null
docker run --rm --name wordgame-local -p 127.0.0.1:8000:8000 -e WORDGAME_COOKIE_SECURE=false --mount "type=bind,source=$($PWD.Path)\data,target=/data" wordgame:local
```

Visit <http://127.0.0.1:8000/api/health>. The expected response is
`{"status":"ok"}`.

Stop the container with Ctrl+C in its terminal. Docker removes the stopped
container but keeps the image and files in `data`. Startup initializes or
reopens `/data/wordgame.sqlite3`.

After changing application code or the Dockerfile, rebuild the image and
recreate the container to use the changes.

## Deployment

The release workflow deploys merges to `main`. Local instructions above do not
deploy anything to the VPS.

For the VPS account, directory ownership, and persistent storage setup, see
[deployment/README.md](deployment/README.md). Deployment connects as `debian`,
runs the container as the `wordgame` service account, and mounts
`/srv/wordgame/data` at `/data`. The production Compose configuration supplies
the public HTTPS origin and retains secure cookies.

Before deploying the create-game endpoint, verify it with the actual
Gunicorn/Caddy configuration and persistent mount, and confirm database backup
and restore procedures. Local test results alone do not establish production
readiness.

Gunicorn's optional management socket is currently disabled; the decision is
recorded in [OPEN-QUESTIONS.md](OPEN-QUESTIONS.md#gunicorn-administration-interface).

See [WORDGAME-DESIGN.md](WORDGAME-DESIGN.md) for the design and remaining game
milestones.
