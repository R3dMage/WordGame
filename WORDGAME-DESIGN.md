# Wordgame API proof of concept

Build a Scrabble-style game for friends to play asynchronously. Use standard Scrabble as the default reference for the board and premium squares, tile placement, scoring, and turn structure. Start with a JSON API that owns game state, then add a web client, then consider native clients. The first proof of concept is complete when two friends can create, join, and return to the same game. Aim for work sessions of 1–2 hours, each with a result we can demonstrate.

## Starting point

The VPS has Docker, Caddy, and Git. DNS for `wordgame.r3dmage.com` points to the VPS. UFW allows incoming HTTP and HTTPS on TCP ports 80 and 443. The owner confirmed that Caddy displays **Wordgame is online** over HTTPS. Start from that working setup.

Use Flask for the API, Gunicorn to run Flask in Docker, and SQLite for persistent data. Caddy receives public HTTPS requests and forwards `/api/*` to Gunicorn, keeping the path intact. Publish the container port on the VPS loopback address so Caddy can reach it locally. Mount a writable host directory for SQLite so the database survives container replacement. Keep any required application secrets outside source control. The opaque, database-backed session design below does not require a session-signing key.

## Development database policy

During development and beta testing, local and VPS databases are disposable.
WordGame creates the current SQLite schema in an empty database and reuses
existing tables on restart. Games, seats, sessions, and invites survive
ordinary restarts. Startup never deletes a database, checks a schema version,
or migrates data.

When the schema changes, update its single definition in
[`SqliteGameStorage`](infrastructure/sqlite_game_storage.py) and
[recreate development databases](DEVELOPER-REFERENCE.md#resetting-a-development-database).
Notify Violet before merging a change that requires a VPS reset. She handles
the reset manually before the first [VPS release](DEVELOPER-REFERENCE.md#deployment)
that includes the change. Revisit this policy before keeping production player data.

## First win — Flask answers through Caddy

Implement `GET /api/health` to return HTTP 200 with `{"status":"ok"}`. Verify it locally before wiring Caddy to it. Preserve the existing test response at `/` while adding the API route.

**Done when** a request from outside the VPS to `https://wordgame.r3dmage.com/api/health` returns the expected JSON. This proves the public request reaches Flask through Caddy. Database persistence gets its own check in the next win.

## Second win — Create, join, and return

Use three endpoints. The names below are proposed defaults.

| Endpoint | Behavior |
| --- | --- |
| `POST /api/games` | Create a waiting game, assign seat one to the caller's session, and return the game ID and a private invite code. |
| `POST /api/games/join` | Redeem the invite code from the JSON body and assign seat two to the caller's session. Return the game ID and mark the game ready. |
| `GET /api/games/<id>` | For a session with a seat in this game, return the game ID, its waiting or ready status, and the caller's seat. |

The persistent browser cookie carries an opaque random session ID. SQLite holds the session, games, seat assignments, and invite state. Both friends use the same game ID after joining. The server determines the caller's seat from the cookie, so one browser session can hold seats in several games. Use a Secure, HttpOnly, host-only cookie with SameSite=Lax. Session expiry and continued access are unresolved; the comparison implementation uses a fixed 90-day lifetime, which is not an agreed long-term policy. See the security section and OPEN-QUESTIONS.md. Players return in the same browser profile while the cookie is available. Accounts, cross-device recovery, and a game list screen are later work.

Use an unguessable, single-use invite code. Redeem it and assign the second seat in one database transaction. Enforce one occupant per seat and one seat per session per game. Keep credentials out of game responses and logs, and send private responses with `Cache-Control: no-store`.

**Done when** two separate local `curl` cookie files can create and join a game and each read its own seat. A third cookie file cannot read the game or reuse the invite. Recreate the API container, then prove the first two cookie files still work. Create a second game with the first cookie file and confirm it retains access to the first game.

## Security design

Recorded: 2026-12-07, from the review with Violet. This section records the
security approach discussed for the create-game comparison and distinguishes it
from policies still requiring agreement. It does not establish production
acceptance or authorize implementation changes, additional checks, or tooling.
The comparison currently implements creation only; joining and retrieval remain
later work.

### Anonymous session identity and credential storage

The reviewed approach uses an opaque session token to identify a browser, rather
than a user account. The token contains no encoded username, game ID, or seat.
One session can own seats in multiple games; a public game ID alone is not proof
of membership.

- `SystemIdentifierGenerator.new_session_token()` calls Python's standard-library
  `secrets.token_urlsafe(32)`. This generates 32 random bytes (256 bits) represented
  as 43 URL-safe characters. The argument is a byte count, not a character count.
- The original token is returned in the `wordgame_session` cookie, not in the
  game JSON body. Keep raw credentials out of application logs.
- SQLite stores the token's SHA-256 digest, represented by `hexdigest()` as 64
  hexadecimal characters. Hashing permits recognition without retaining a usable
  session credential in the database. Hexadecimal text is a storage convenience,
  not an additional security measure; the digest itself is 32 bytes.
- On a subsequent request, the service encodes the supplied token as UTF-8 bytes,
  hashes it the same way, and asks storage for the matching session. Reusing a
  valid session does not generate or return a replacement token.

This uses database-backed opaque credentials, not Flask's signed session-cookie
payload. The current design does not need a session-signing key. Possession of
the original token remains sensitive; knowing the public hashing algorithm does
not replace possession of the token.

The comparison limits received token text to 128 characters before lookup.
That is an implementation input bound, not the generated token length or an
independently agreed permanent validation policy.

### Browser origin checks and native clients

The origin check is a provisionally accepted CSRF-related protection layer. It
addresses another website causing a browser request to our API; it does not
prevent malicious scripts already executing within our own website (XSS).

An origin is the source page's scheme, hostname, and port, without its path.
For example, a browser page at `https://wordgame.r3dmage.com/play` normally sends
`Origin: https://wordgame.r3dmage.com` when it submits a create-game request.
The browser controls that header for page scripts.

- The games Blueprint checks Origin before its endpoint handler runs. A supplied
  origin differing from the expected value receives HTTP 403 before creation.
- The expected public origin comes from server configuration, using
  `WORDGAME_PUBLIC_ORIGIN`. The current production Compose configuration defaults
  it to `https://wordgame.r3dmage.com` and permits an explicit override.
- Without that setting, the comparison derives an expected origin from Flask's
  request URL. Production behind Caddy needs the configured public HTTPS origin
  because Caddy can forward the request to Flask using internal HTTP.
- The current web-client assumption is that the web client and API share an
  origin. A web client hosted elsewhere needs a deliberately agreed policy.
- Native clients such as .NET HttpClient do not need to invent a browser Origin.
  The current implementation permits requests without that header. A native
  program can also construct its own header, so Origin is not authentication;
  the session credential still identifies the caller.

Missing Origin remains a policy gap to resolve before production acceptance of
browser state-changing requests. Permitting it supports native clients, but does
not prove a request is safe or establish a complete CSRF defense. Agree on the
missing-header handling and any complementary protection before changing it.

### Privacy of game responses

The reviewed default is `Cache-Control: no-store` on responses handled by the
games Blueprint. Its `after_request` hook adds the header after the handler
produces a response and before Flask sends that response to the client.

`no-store` instructs private and shared HTTP caches not to store the response.
This avoids retaining reusable cached copies of caller-specific game responses.
It does not prevent saving the game in SQLite or retaining the session cookie.

The policy applies across HTTP methods, including future GET endpoints on this
Blueprint. It does not apply to unrelated routes such as the health endpoint.
The current assignment is unconditional and overrides any handler-supplied
Cache-Control value. Exceptions or a default-only policy were discussed as
future options, not selected or implemented.

### HTTPS and cookie configuration

Production uses HTTPS between the browser and Caddy. Caddy forwards API traffic
to the container's HTTP listener on a loopback-bound host port. The browser-facing
HTTPS connection is what matters for the cookie's Secure attribute.

The session cookie is Secure by default, HttpOnly, host-only (no Domain
attribute), SameSite=Lax, and scoped to `/`:

- Secure restricts sending the cookie to HTTPS, subject to browser localhost
  exceptions. It does not enable HTTPS on the server.
- HttpOnly prevents page JavaScript from reading the cookie.
- Host-only restricts the cookie to the host that set it.
- SameSite=Lax restricts sending the cookie with cross-site requests; it is one
  protection layer, not a substitute for an agreed complete CSRF policy.

Today's review confirmed the existing local commands use HTTP: the Flask dev
server at `http://127.0.0.1:5000` and the local container at
`http://127.0.0.1:8000`. The comparison provides an explicit development override,
`WORDGAME_COOKIE_SECURE=false`, to omit Secure for HTTP development. The setting
changes the cookie attribute, not the server protocol. Production retains the
secure default.

The permanent local HTTP/HTTPS development policy has not been explicitly
agreed. Local HTTPS and its certificate setup have not been configured. The
README's local Docker example currently puts the override in a later note;
align the operating instructions with the agreed policy rather than expecting
Violet to infer configuration. Updating those commands is a separate change.

### Expiration and lasting ownership remain unresolved

The current session and cookie lifetime is fixed at 90 days from session
creation; creating more games does not extend it. New sessions do not inherit
old seats. This can strand a recently created or ongoing game when its browser
identity expires, even though the game and seat records remain stored.

Do not treat this as an accepted long-term lifetime or access-continuity policy.
See [Session expiry and continued access to games](OPEN-QUESTIONS.md#session-expiry-and-continued-access-to-games)
for the decision to make about renewal, recovery, and retained ownership.

Future user/account IDs could provide a stable identity to which browser/device
sessions attach. A user ID would identify an account; a session token would
remain a credential. Account design and migration of anonymous seats remain
later work, not a change authorized by this note.

### References

- [Python secure token generation](https://docs.python.org/3/library/secrets.html#secrets.token_urlsafe)
- [Python hash digest representation](https://docs.python.org/3/library/hashlib.html#hash.hexdigest)
- [OWASP origin verification for CSRF](https://cheatsheetseries.owasp.org/cheatsheets/Cross-Site_Request_Forgery_Prevention_Cheat_Sheet.html#using-standard-headers-to-verify-origin)
- [MDN cookie attributes](https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/Set-Cookie)
- [MDN Cache-Control](https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/Cache-Control)

## Next steps

This replaces the former "Later wins" list with a proposed backlog. Create,
join, and read are implemented. The priorities below are a planning proposal;
session policy, game rules, and implementation scope still need agreement when
we reach them. No application changes are authorized by this list.

### How to use the estimates

Aim for about an hour per sitting. Each row has a concrete stopping point;
**1-2 hours** means it may take two sittings, not that we should rush it into one.
Estimates include focused design discussion, implementation, relevant existing
local automated tests, and review together. They are working ranges, not
deadlines. Re-estimate after the first few chunks using our actual pace.
Substantial learning detours, deployment, and new testing infrastructure are
outside these estimates.

API behavior can be developed using the existing Flask test client and temporary
SQLite databases before a UI exists. A thin web client comes early here because
seeing and using the game will make later work easier to evaluate. We do not need
a draggable board to create a game or pass a turn.

### A. Keep an active player's access working — 3-5 hours

There is currently no separate user record: seats reference the browser session
hash directly. The session and cookie expire 90 days after creation, and reading
or creating more games does not renew them. Expiry strands access, rather than
deleting the games.

For the smallest next increment, consider renewing a still-valid session during
use while preserving its seats. This helps returning players, but cannot recover
a lost cookie or a session that has already expired. A stable player identity
with recoverable sign-in is a separate, larger option; renewal does not solve it.
The estimates below assume we choose renewal first. If recovery is required now,
design and estimate that path before implementing A2.

| Chunk | Estimate | Result / stopping point |
| --- | --- | --- |
| A1. Agree on access continuity | 1 hour | Decide what active use renews, when renewal happens, the lifetime, and what players should expect after inactivity or cookie loss. Record the decision against the existing [expiry question](OPEN-QUESTIONS.md#session-expiry-and-continued-access-to-games). |
| A2. Implement stored renewal | 1-2 hours | Renew eligible sessions without replacing ownership. Time-controlled service/storage tests cover the renewal boundary, an already-expired session, and multiple games retaining their seats. |
| A3. Keep the browser cookie in step | 1-2 hours | Apply the agreed renewal behavior to the relevant API responses. Tests show browser and stored expiry agree, including a game created just before the original expiry. Update the API reference. |

Likely files: `application/session_lookup.py`, `application/session_identity.py`,
the session models/storage contract, `infrastructure/sqlite_game_storage.py`,
`api/session_cookie.py`, affected handlers, and their tests. Retrieval currently
never writes or sets a cookie; changing that behavior needs an explicit decision
in A1.

### B. Use the existing game API in a small web client — 6-11 hours

Start with ordinary forms and a game status page at the API's hostname. Choose
the small HTML/CSS/JavaScript structure together; no frontend framework is
assumed. This client can show waiting/ready status before turns or tiles exist.

| Chunk | Estimate | Result / stopping point |
| --- | --- | --- |
| B1. Agree on browser request protection | 1 hour | Resolve the existing missing-Origin/CSRF question for browser writes and its effect on native clients. Record the chosen approach before adding browser actions. |
| B2. Create a game from a page | 1-2 hours | Add the page structure and create action, plus the agreed request protection. Show the game ID and private invite code; cover the new behavior with local tests. |
| B3. Join and return to a game | 1-2 hours | Add an invite form and game page using the existing join/read endpoints. Returning to a saved game URL reads the caller's seat and current status. |
| B4. Explain failures in the client | 1-2 hours | Show useful unavailable-session/game and request-failure messages, with a retry where appropriate. Do not promise recovery we have not built or silently replace the player's identity while reading a game. |
| B5. List this player's games in the API | 1-2 hours | Add a membership-filtered list so remembering game URLs is unnecessary. Tests prove another session's games are not returned. Agree the response fields before coding. |
| B6. Show that list on the home page | 1-2 hours | Display links and status for the player's games, including an empty state. Use the same list for terminal games once lifecycle work is available. |

Likely files: new web page/static assets and their Flask registration, the games
Blueprint, a list-games service/handler and storage query, tests, and the API
reference. Agree concrete names and boundaries before adding files. Use local
automated checks already supported by the project; agree any browser automation
or additional service-based verification separately.

### C. Let games end without deleting their history — 7-13 hours

Keep three concerns distinct: a credential expires, a game ends, and stored
records may eventually be deleted. Ending a game should leave a readable result
for an authorized player. Session renewal alone does not guarantee permanent
access to that history.

Proposed lifecycle to discuss: a waiting game can be joined, cancelled, or expire;
a two-player game can end by resignation, inactivity, or game rules. Decide
whether `ready` becomes the playable state or a separate start/active state is
useful. Record why and when a game ended. Do not choose arbitrary timeout values
as implementation defaults.

| Chunk | Estimate | Result / stopping point |
| --- | --- | --- |
| C1. Agree on states and deadlines | 1 hour | Write allowed transitions, who can trigger them, waiting/inactivity limits, and what counts as activity. Decide what an existing waiting/ready game means under the new policy. Reading a page should not automatically keep an abandoned game alive. |
| C2. Persist lifecycle information | 1-2 hours | Add the agreed states, timestamps, and end reason to the current SQLite schema. Test that they survive a restart. |
| C3. Expire waiting games and their invites | 1-2 hours | Enforce the waiting deadline on join and relevant reads/listing. Tests cover just before/at the deadline and a join competing with expiry; a late invite cannot revive the game. |
| C4. Cancel an unjoined game | 1-2 hours | Add the creator's cancellation action. Its transaction prevents a competing join from both succeeding and leaves the ended game readable. |
| C5. Resign from a two-player game | 1-2 hours | Add a member-only resignation action and record the agreed outcome. Ended games reject subsequent state-changing game actions. |
| C6. End inactive two-player games | 1-2 hours | Enforce the agreed inactivity deadline using the injected clock. Tests show that a late action cannot revive an ended game and a page read does not extend its life. |
| C7. Show lifecycle and end actions in the UI | 1-2 hours | Display the reason a game ended, expose cancel/resign where allowed, and keep ended games accessible from the game list. |

Likely files: game models, lifecycle rules/application services, storage contract
and SQLite transactions, handlers, web assets, and corresponding tests.
Keep the transition rules independent of HTTP and SQL.

For a small first implementation, consider checking deadlines when games are
accessed instead of introducing a background service. The deadline still blocks
late actions, but an untouched database row may not be marked ended until it is
accessed. If games must be marked ended while nobody is using the app, include a
scheduled process and estimate its operation separately. Logical expiry does not
reclaim database space; retention/cleanup is later work below.

### D. Take turns and pass — 4-7 hours

The client only needs to display whose turn it is and provide a Pass button.
This is a turn-management milestone, not yet a complete playable word game.

| Chunk | Estimate | Result / stopping point |
| --- | --- | --- |
| D1. Establish turn state | 1-2 hours | Agree who starts and how joining starts play. Persist the current seat and game version and decide the consecutive-pass ending rule. |
| D2. Implement an atomic pass | 1-2 hours | Check membership, playable state, deadline, expected version, and turn order in one transaction. Advance once, update meaningful activity, and implement the agreed pass-ending behavior. Tests include duplicate/competing submissions and terminal games. |
| D3. Expose pass and turn information | 1-2 hours | Add the pass endpoint and extend game reads. Local API tests show both seats observing the new turn and a stale submission receiving a useful conflict response. Document how clients refresh after a conflict. |
| D4. Add the Pass button | 1 hour | Show the current turn and update the page after passing. Handle stale state by reading the game again; the server remains responsible for enforcing all rules. |

Likely files: turn rules/service, game models and SQLite storage,
pass handler and read responses, web assets, and tests. Reuse the lifecycle
boundaries established in C rather than building a second way to end games.

### E. Play an opening word — 12-24 hours

This is several features, not a one-hour task. Use standard Scrabble as the
starting reference, but agree the exact rules and dictionary before coding them.
The initial UI can use click-to-select tiles and board cells; drag-and-drop and
visual polish can wait. Each row is estimated at **1-2 hours**.

| Chunk | Result / stopping point |
| --- | --- |
| E1. Specify the opening-play rules | Choose the dictionary and its distribution/licensing approach, board/premium layout, tile distribution, rack size, blanks, opening placement, scoring, and replenishment rules. Record examples to test. If dictionary investigation exceeds the estimate, stop and re-estimate. |
| E2. Model the board, tiles, racks, and bag | Add rule-oriented data structures independent of Flask/SQLite, with focused tests of the agreed representation and tile accounting. |
| E3. Persist the play state | Store the board, racks, ordered bag, and scores in the current SQLite schema. Verify that play resumes after a restart and agree how to handle a ready game with no saved play state. |
| E4. Deal tiles and return private views | Initialize play using an injectable source of randomness. Each player sees their own rack, public board/scores, and permitted bag count; responses never expose the opponent's rack or bag order. |
| E5. Validate opening placements | Test rack ownership, board bounds, distinct cells, a straight contiguous word, the required opening square, and blank assignments. Reject invalid plays without changing the game. |
| E6. Validate dictionary membership | Connect the chosen dictionary through a small explicit boundary and test accepted/rejected words and agreed normalization. Document how the dictionary is installed and maintained. |
| E7. Compute opening scores | Test premium squares, blank values, and any rack-clearing bonus using agreed examples. The server computes the score from placements. |
| E8. Commit the opening move atomically | Save placement, score, rack/bag changes, turn, activity, and version together. Storage tests cover rollback and competing submissions for the same turn. |
| E9. Apply end scoring to existing end rules | Once racks and scores exist, implement the agreed score treatment for pass endings, resignation, and timeout. Test that a terminal result is applied once; do not leave the earlier turn-only ending behavior accidentally in place. |
| E10. Add the play endpoint | Accept tile placements and an expected version. API tests verify authorization, validation errors, private responses, and both players reading the committed result. |
| E11. Display the board and caller's rack | Render the current game state and select candidate placements locally. Keep the UI small enough to understand and maintain. |
| E12. Submit and show the opening play | Submit selected placements and refresh board, rack, score, and turn. Show rejected plays without losing track of the server's state. Document the milestone's limit: later connected plays are still next. |

Likely files: a cohesive game-rules area, application play service and dictionary
boundary, SQLite play-state storage, play handler/read responses, web
assets, and unit/storage/API tests. Agree the concrete file plan before E2;
neither one giant handler nor a speculative general game engine is the goal.

### Work after those milestones

These are larger items to split into hour-sized chunks when their prerequisites
are clearer. Ranges are provisional and include local tests and review.

| Item | Rough estimate | Scope / dependency |
| --- | --- | --- |
| Connected plays and cross-words | 5-10 hours | Extend placement validation and scoring beyond an empty board, with examples covering all newly formed words. After E. |
| Exchange tiles | 2-4 hours | Agree bag-size limits, exchange/draw order, turn and scoreless-turn effects, then add an atomic action and UI. After E. |
| Complete natural end-of-game rules | 3-6 hours | Add rack-empty/bag-empty and remaining scoreless-turn conditions, final rack adjustments, and readable results. Build on C's terminal states and E9; this is required for a complete game. |
| Recover identity / use another device | Design: 1-2 hours; implementation: re-estimate | Choose the promised recovery/sign-in experience first. A stable player ID separates seat ownership from expiring credentials, but alone provides no proof of identity or recovery. Include anonymous-seat migration. Move this earlier if A1 requires it. |
| Retention and cleanup | 3-6 hours | Agree how long ended games and unused records remain, then add an explicit cleanup operation and deletion tests. Do not delete sessions still owning retained seats without a deliberate ownership policy. Scheduling is additional if required. |
| Backup and restore | Plan: 1 hour; setup/rehearsal: re-estimate | Confirm what exists, agree an off-server backup and restore procedure, and verify restoration before relying on games worth keeping. Server changes and transfers need separate agreement. |
| Container HTTP verification | Plan: 1 hour; implementation: re-estimate | Revisit the [deferred integration-suite question](OPEN-QUESTIONS.md#container-based-api-integration-suite); agree its added value and operational scope before adding or running tooling. |

The proposed A-E path totals roughly **32-60 hours**, not including these later
items. That is a planning envelope, not a commitment or a production-readiness
claim. The next useful sitting is **A1: decide what continued access should mean**.
Do not wait for all 32 chunks to be fully specified before starting; refine one
small agreed implementation scope at a time.

Revisit PostgreSQL only if multiple app servers or sustained write contention
become real constraints. Native clients, notifications, and UI polish can be
planned when the basic game experience works.

## Working with the project owner

Use this as the handoff for implementation. Begin with the first win when the owner asks to build. For any step the owner needs to take, say what is already confirmed, where to take the step, what it does, and what the result will tell us. Give one path at a time. When troubleshooting, quote the exact evidence and explain how it leads to the next check. Record the commands that actually worked so the owner can reproduce the deployment.

