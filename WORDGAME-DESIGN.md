# Wordgame API proof of concept

Build a Scrabble-style game for friends to play asynchronously. Use standard Scrabble as the default reference for the board and premium squares, tile placement, scoring, and turn structure. Start with a JSON API that owns game state, then add a web client, then consider native clients. The first proof of concept is complete when two friends can create, join, and return to the same game. Aim for work sessions of 1–2 hours, each with a result we can demonstrate.

## Starting point

The VPS has Docker, Caddy, and Git. DNS for `wordgame.r3dmage.com` points to the VPS. UFW allows incoming HTTP and HTTPS on TCP ports 80 and 443. The owner confirmed that Caddy displays **Wordgame is online** over HTTPS. Start from that working setup.

Use Flask for the API, Gunicorn to run Flask in Docker, and SQLite for persistent data. Caddy receives public HTTPS requests and forwards `/api/*` to Gunicorn, keeping the path intact. Publish the container port on the VPS loopback address so Caddy can reach it locally. Mount a writable host directory for SQLite so the database survives container replacement. Keep any session-signing secret outside source control and stable across deployments.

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

The persistent browser cookie carries an opaque random session ID. SQLite holds the session, games, seat assignments, and invite state. Both friends use the same game ID after joining. The server determines the caller's seat from the cookie, so one browser session can hold seats in several games. Use a Secure, HttpOnly, host-only cookie with SameSite=Lax. Use 90 days as a proposed starting lifetime. Players return in the same browser profile while the cookie is available. Accounts, cross-device recovery, and a game list screen are later work.

Use an unguessable, single-use invite code. Redeem it and assign the second seat in one database transaction. Enforce one occupant per seat and one seat per session per game. Keep credentials out of game responses and logs, and send private responses with `Cache-Control: no-store`.

**Done when** two separate local `curl` cookie files can create and join a game and each read its own seat. A third cookie file cannot read the game or reuse the invite. Recreate the API container, then prove the first two cookie files still work. Create a second game with the first cookie file and confirm it retains access to the first game.

## Later wins

1. **Pass a turn.** Decide who starts. The server checks membership and turn order. Use a game version and a transaction so two submissions for the same turn can advance it only once.
2. **Play an opening word.** Use standard Scrabble as the starting point for the board, tile distribution, and scoring. Choose the dictionary and document any house rules before implementing this slice. Clients submit tile placements. The server validates them, computes the score, draws replacements, and advances the turn in one transaction. Each player sees their own rack. The bag order stays private.
3. **Extend play.** Add connected plays and cross-words, then tile exchange and end-of-game rules in subsequent slices.
4. **Add the web client.** Serve it at the same hostname and have it call `/api/...`. Start with create, join, and return. Add native clients later against the same game API and decide how sign-in and device access should work at that stage.

Keep game rules separate from HTTP routes and database operations so the rules can be tested directly. Version SQLite schema changes when the database is introduced. Before keeping games that matter, set up an off-server backup and test restoring it. Revisit PostgreSQL if multiple app servers or sustained write contention become a real constraint.

## Working with the project owner

Use this as the handoff for implementation. Begin with the first win when the owner asks to build. For any step the owner needs to take, say what is already confirmed, where to take the step, what it does, and what the result will tell us. Give one path at a time. When troubleshooting, quote the exact evidence and explain how it leads to the next check. Record the commands that actually worked so the owner can reproduce the deployment.
