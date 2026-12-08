# Wordgame API proof of concept

Build a Scrabble-style game for friends to play asynchronously. Use standard Scrabble as the default reference for the board and premium squares, tile placement, scoring, and turn structure. Start with a JSON API that owns game state, then add a web client, then consider native clients. The first proof of concept is complete when two friends can create, join, and return to the same game. Aim for work sessions of 1–2 hours, each with a result we can demonstrate.

## Starting point

The VPS has Docker, Caddy, and Git. DNS for `wordgame.r3dmage.com` points to the VPS. UFW allows incoming HTTP and HTTPS on TCP ports 80 and 443. The owner confirmed that Caddy displays **Wordgame is online** over HTTPS. Start from that working setup.

Use Flask for the API, Gunicorn to run Flask in Docker, and SQLite for persistent data. Caddy receives public HTTPS requests and forwards `/api/*` to Gunicorn, keeping the path intact. Publish the container port on the VPS loopback address so Caddy can reach it locally. Mount a writable host directory for SQLite so the database survives container replacement. Keep any required application secrets outside source control. The opaque, database-backed session design below does not require a session-signing key.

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

## Later wins

1. **Pass a turn.** Decide who starts. The server checks membership and turn order. Use a game version and a transaction so two submissions for the same turn can advance it only once.
2. **Play an opening word.** Use standard Scrabble as the starting point for the board, tile distribution, and scoring. Choose the dictionary and document any house rules before implementing this slice. Clients submit tile placements. The server validates them, computes the score, draws replacements, and advances the turn in one transaction. Each player sees their own rack. The bag order stays private.
3. **Extend play.** Add connected plays and cross-words, then tile exchange and end-of-game rules in subsequent slices.
4. **Add the web client.** Serve it at the same hostname and have it call `/api/...`. Start with create, join, and return. Add native clients later against the same game API and decide how sign-in and device access should work at that stage.

Keep game rules separate from HTTP routes and database operations so the rules can be tested directly. Version SQLite schema changes when the database is introduced. Before keeping games that matter, set up an off-server backup and test restoring it. Revisit PostgreSQL if multiple app servers or sustained write contention become a real constraint.

## Working with the project owner

Use this as the handoff for implementation. Begin with the first win when the owner asks to build. For any step the owner needs to take, say what is already confirmed, where to take the step, what it does, and what the result will tell us. Give one path at a time. When troubleshooting, quote the exact evidence and explain how it leads to the next check. Record the commands that actually worked so the owner can reproduce the deployment.

