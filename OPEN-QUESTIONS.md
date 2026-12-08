# Open design questions

## Gunicorn administration interface

Recorded: 2026-12-05. Status: unresolved; revisit with Violet before deciding the
long-term configuration. Violet would prefer to retain the administration
interface if practical. Recording this question does not authorize another
configuration change.

### Current state

The Dockerfile currently passes `--no-control-socket` to Gunicorn. This disables
its optional local administration connection, used by the `gunicornc` tool for
operations such as inspecting workers and requesting reloads. The HTTP listener
serving the game API remains enabled.

The flag was added while revising deployment to run under the VPS's named
`wordgame` service account. The concern was that this account might not have a
writable home directory inside the image, where Gunicorn normally places its
control socket when no runtime directory is configured.

This was a preventative choice, not a fix for an observed API failure caused by
the control socket. The configuration was tested with the interface disabled;
that does not prove disabling it was necessary. Gunicorn's control-server startup
code can log a warning and continue if starting the interface fails.

### Resolve later

- Explain what the administration commands offer and how they would be used in
  this container deployment, including their relationship to Docker's lifecycle
  controls.
- Evaluate retaining the interface with an explicit writable socket location and
  suitable access permissions, without assuming a home directory exists for the
  selected runtime account.
- Test the chosen configuration under the service-account deployment, including
  an actual administration command and normal API requests.
- Agree on the decision with Violet, then update the Dockerfile and operating
  instructions together. Do not treat the current disabled state as the agreed
  permanent design.

References:

- [Gunicorn control-interface settings](https://gunicorn.org/reference/settings/#control_socket)
- [Control-server startup in Gunicorn 27.0.1](https://github.com/benoitc/gunicorn/blob/27.0.1/gunicorn/arbiter.py#L935-L957)

## Session expiry and continued access to games

Recorded: 2026-12-07. Status: unresolved; agree on access continuity with Violet
before treating the current session lifetime as the long-term design. Recording
this question does not authorize an implementation change.

### Current behavior and concern

The anonymous browser session expires 90 days after its creation. Creating more
games does not extend that expiry. Seats in multiple games reference the same
session hash. After expiry, a create-game request establishes a new session;
that new session does not inherit the old session's seats.

For example, a player could create one game per day and begin another shortly
before the original session expires. Expiring that identity would strand even
the recently created game. The games and seats remain stored; the problem is
continued access, not deletion. Retrieval and gameplay are not implemented in
this comparison, so this is a consequence of the identity design rather than an
observed interruption during gameplay.

### Resolve before relying on this for ongoing games

- Agree what access continuity players should expect during active play, after
  inactivity, and after losing their cookie.
- Design session renewal or recovery, and distinguish expiring credentials from
  continued ownership of games. A future user/account ID could provide stable
  ownership, but that feature and its migration are not yet designed.
- Agree on the lifetime policy rather than assuming that 90 days from the first
  game is acceptable. Consider both security and the long-running game experience.
- Specify behavior and tests around expiry, including a newly created game near
  the session's expiry and preservation of existing seat ownership.

## Container-based API integration suite

Recorded: 2026-12-07. Status: deferred until more endpoints, including game
retrieval, are implemented. Violet agreed to keep the current integration tests
unchanged for now.

### Future direction

Revisit a scripted suite that sends actual HTTP requests to the application
running in a container. With retrieval available, complete workflows can verify
created games through the public API. Consider which existing in-process flows
it would replace or complement, rather than automatically duplicating every
scenario at both levels.

### Agree before implementation

- Select the workflows and explain what each establishes beyond the unit and
  focused storage tests.
- Define isolated test data, caller cookies, container startup/readiness, and
  cleanup responsibilities.
- Describe the files, their locations, the commands, and their effects before
  creating scripts or other supporting tooling.
- Decide when the suite should run in CI. Running around merges to the default
  branch is a possibility; the exact branch and pre-merge or post-merge trigger
  have not been selected.

This note records future work only. It does not authorize scripts, container
runs, changes to the existing tests, or CI configuration changes now.
