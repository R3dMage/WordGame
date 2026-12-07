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
