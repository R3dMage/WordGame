# Wordgame developer reference

See the [README](README.md) for local setup and Docker commands.

## API endpoints

| Endpoint | Behavior |
| --- | --- |
| `GET /api/health` | Return HTTP 200 and `{"status":"ok"}`. |
| `POST /api/games` | Create a waiting game and assign seat one to the identified player. Create a session if needed, or reuse an unexpired session. Return HTTP 201 with `game_id`, `status`, `seat`, and a private `invite_code`. |
| `POST /api/games/join` | Redeem an invite, assign seat two to the identified player, and mark the game ready. Return HTTP 200 with `game_id`, `status`, and `seat`. |
| `GET /api/games/<game_id>` | For a recognized player with a seat in the game, return HTTP 200 with `game_id`, `status`, and the caller's `seat`. |

The creation response includes a `Location` header for reading the created game.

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

Create and join resolve identity after request validation. A recognized session
supplies its player ID. Otherwise the provider saves a player and session together
before the game operation. After creating a response, the handler adds
the new cookie directly, including on a rejected invite or a handled storage error
during the game operation. A retry can then use the saved identity. Malformed join requests and
blocked origins create nothing. If saving the identity fails, the game service
never runs and the browser receives no new cookie.

The join transaction assigns seat two, marks the game ready and removes the invite
together. A failed join leaves the game, seats and invite unchanged. A player
cannot occupy both seats, even from different sessions. Only one competing
joiner can redeem an invite.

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
| 403 | `GA-002` | The identity provider denied access to create or join. |
| 404 | `GI-001` | Invitation unavailable, including a code already redeemed. |
| 404 | `GA-001` | Game unavailable: missing, invalid, unknown, or expired session; missing game; or no seat for this player. |
| 409 | `GI-002` | This player already has a seat in the game. |
| 503 | `ST-001` | Storage temporarily busy; `Retry-After: 1` asks the caller to retry. |
| 500 | `ST-002` | Storage failure; technical details are logged rather than returned. |

Prefixes identify request (`RQ`), security (`SC`), game invitation (`GI`), game
access (`GA`), and storage (`ST`) errors. Numbers increase within each category,
and assigned codes keep their meaning. Clients should use the code and HTTP
status rather than interpreting message text. The same storage codes and messages
apply to creation, joining, and retrieval; the origin check applies to all three
endpoints. Existing creation and origin-check errors now use this shape instead
of the previous `error` field, while retaining their HTTP statuses. Framework
responses for unmatched routes and unsupported methods retain Flask's default
format.

Repeating a successful join returns `404` even for the successful caller,
because the invite was deleted. If the first response carrying a new session
cookie is lost, resubmitting the code cannot recover that identity. Recovery and
repeat-success responses are not implemented. Existing session-expiry and
browser-origin policy questions remain unresolved; see `OPEN-QUESTIONS.md`.

## Read a game

Send a GET request to the creation response's `Location`, using the same browser
or client's saved `wordgame_session` cookie. A joining player uses the game ID
returned by the join response:

```http
GET /api/games/<game_id>
Cookie: wordgame_session=<saved session token>
```

Successful JSON contains exactly these fields, for example before a friend joins:

```json
{"game_id":"<game_id>","status":"waiting","seat":1}
```

After joining, both players see `status: "ready"`; each sees their own seat
(`1` for the creator, `2` for the joining player). Session credentials and invite
codes are not returned. Game IDs identify games but do not grant access to them.

Session and membership failures, including a missing game, return HTTP 404 with
the same JSON:

```json
{"errorCode":"GA-001","message":"This game is unavailable."}
```

The internal rejection reason is logged without the session token. Unexpected
storage failures use the existing exception logging approach and return the
generic `ST-002` error; busy storage returns `ST-001` with `Retry-After: 1`.

Retrieval does not change stored data or set, replace, or renew the session
cookie. It sends `Cache-Control: no-store`, including on handler errors and
origin rejections. An expired session cannot read its games; session renewal
and recovery remain unresolved as described in `OPEN-QUESTIONS.md`.

## Test and coverage reference

**Aim for 100% statement and branch coverage.** A coverage gap alone does
not block a change. Use the report to find untested behavior and add tests
where they protect a requirement or catch a realistic failure.

Activate the virtual environment from the repository folder using the
[Windows setup](README.md#run-locally-on-windows).

```powershell
python -m coverage run -m unittest discover -s tests -v
python -m coverage report
```

The [coverage settings](.coveragerc) include `app`, `startup`, `api`,
`application`, and `infrastructure` with no project-specific exclusions.
Read the `TOTAL` row for overall coverage and the `Missing` column for
untested lines and branches. There is no minimum percentage to pass.

If Python reports `No module named 'coverage'`, install `requirements-dev.txt`
using the [first-time setup](README.md#first-time-setup).

Tests use Python's built-in `unittest` and `unittest.mock`:

- `tests/unit` tests application and HTTP behavior with supplied mocks, without
  creating SQLite databases.
- `tests/integration` uses real temporary SQLite databases to test persistence,
  rollback, restart, and concurrency.
- `tests/test_health.py` tests the health endpoint with an injected mock.

To run either group separately:

```powershell
python -m unittest discover -s tests/unit -v
python -m unittest discover -s tests/integration -v
```

The [CI workflow](.github/workflows/ci.yml) runs on pull requests to `main`.
It installs `requirements.txt`, runs all tests with `unittest`, and builds the
Docker image if tests pass. It does not currently measure or enforce coverage.

## Application structure

- `api/create_game_handler.py`, `api/join_game_handler.py`, and
  `api/get_game_handler.py` contain the HTTP handlers registered by
  `api/games_blueprint.py`. `api/session_cookie.py` applies the cookie settings
  directly to the response for creation and joining. Retrieval never sets a cookie.
- `application/create_game.py` handles game creation, first-seat assignment,
  and invite generation and hashing. `application/join_game.py` coordinates
  invite redemption. `application/get_game.py` verifies membership by player ID.
- Handlers receive a `PlayerIdentityProvider` from startup. The anonymous provider
  uses `SessionLookup` for read-only recognition. Only create and join call
  `resolve_or_create`. Game services receive the resulting player ID.
  See `tests/integration/test_identity_provider.py` for a cookie-free example
  using a different provider and the same game services.
- `application/identity_models.py` holds player and session data. SQLite implements
  both `IdentityStorage` and `GameStorage`. A player and initial session are saved
  independently of any game.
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

Both `sessions.player_id` and `game_seats.player_id` reference `players.id`.
Players can have a null display name. Removing a session leaves seat ownership intact.

### Resetting a development database

During development and beta testing, WordGame uses
[one current SQLite schema](infrastructure/sqlite_game_storage.py).
Startup creates six `STRICT` tables in an empty database. Ordinary restarts
preserve players, sessions, games, seats, invites, and play states. WordGame
never resets a database automatically or checks its schema version.

Recreate the development database whenever the schema changes, including
when switching back to a branch that expects a different schema. Skipping
the reset can cause a request to fail later when it uses a missing table
or column. **A reset discards all players, sessions, games, seats, invites,
and play states in that database.**

1. Stop the local Flask app or Docker container using the database.
2. Confirm which file the app uses. Check `WORDGAME_DATABASE` and any Docker
   mount. The [README](README.md#run-locally-on-windows) uses
   `data/wordgame-flask.sqlite3` for Flask and `data/wordgame.sqlite3` for
   local Docker. With no override, Flask uses `instance/wordgame.sqlite3`.
3. Delete only that local development database file. Keep the data directory.
4. Restart the updated app. Confirm that it recreates the file and that
   you can create a new game.

Notify Violet **before merging** a schema change that requires a VPS reset.
The current app can keep using its database until Violet is ready for the
[manual release](#deployment). She stops the old app and deletes the VPS
database manually so the new version can create it on startup.
Revisit the [database policy](WORDGAME-DESIGN.md#development-database-policy)
before entering production with player data worth preserving.

## Deployment

Pull requests to `main` still run tests and build the image automatically.
Pushing or merging to `main` does not start a release, publish an image,
or deploy to the VPS.

### Release the current version of `main` to the VPS

1. Review changes since the last VPS deployment. If a schema change requires
   a reset, coordinate with Violet and wait for her to confirm the reset is
   complete before starting the release.
2. In GitHub, open **Actions** → [**Release**](https://github.com/R3dMage/WordGame/actions/workflows/release.yml)
   and click **Run workflow**.
3. Select `main` under **Branch** and click **Run workflow** to start.
4. Open the run and check that both `publish` and `deploy` succeed.

The [Release workflow](.github/workflows/release.yml) tags the image with
the value in [VERSION](VERSION) followed by a dot and the workflow run number.
It publishes the image to GitHub Container Registry and deploys that same
tag to the VPS. Choosing another branch can still publish an image, but
only `main` runs the deployment job.

### Environment and setup

For local development, see the [README](README.md#run-locally-on-windows).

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
