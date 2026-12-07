# Wordgame

A small Flask API for an asynchronous word game. The current app has one endpoint:

`GET /api/health` returns HTTP 200 and `{"status":"ok"}`.

## Run locally on Windows

Open PowerShell in this project directory. For the first setup:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

The `.venv` directory holds this project's Python environment and installed
packages. Git ignores it; recreate it using these commands on another computer.

Start the app:

```powershell
.\.venv\Scripts\python.exe -m flask --app app run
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

With the project dependencies installed, run this command from the project
directory using its Python environment:

```powershell
python -m unittest discover -s tests -v
```

On Windows, activate `.venv` first or replace `python` with
`.\.venv\Scripts\python.exe`.

The tests use Python's built-in `unittest` framework, so no additional testing
package is needed. The health endpoint test uses Flask's test client to check
the HTTP status, JSON content type, and response data without starting a server.
It does not exercise Gunicorn, Docker, or network connections.

CI can run the same command after installing `requirements.txt`. A failed test
returns a nonzero exit code, allowing CI to mark the run as failed.

## How the app works

In `app.py`, `Flask(__name__)` creates the application. The line
`@app.get("/api/health")` connects GET requests at that path to `health()`.
The function returns a Python dictionary, which Flask converts into JSON.
There are no HTML templates needed for this endpoint.

This follows Flask's [minimal application and JSON response documentation](https://flask.palletsprojects.com/en/stable/quickstart/).

## Run locally with Docker

Build the image from the project directory:

```powershell
docker build -t wordgame:local .
```

Create a local data directory, then start a container with a bind mount:

```powershell
New-Item -ItemType Directory -Force .\data | Out-Null
docker run --rm --name wordgame-local -p 127.0.0.1:8000:8000 --mount "type=bind,source=$($PWD.Path)\data,target=/data" wordgame:local
```

Visit <http://127.0.0.1:8000/api/health>. The expected response is
`{"status":"ok"}`.

Stop the container with Ctrl+C in its terminal. Docker removes the stopped
container but keeps the image and any files in `data`. These local commands
use the image's default `appuser`. VPS deployment instead selects the named
host service account `wordgame`, which owns the data directory. See
[deployment/README.md](deployment/README.md) for server preparation.

The image sets `WORDGAME_DATABASE=/data/wordgame.sqlite3` for future storage
work. The current health-only app does not use that setting or create a database.

Gunicorn's optional management socket is currently disabled in the extracted
deployment configuration. This remains an unresolved choice; see
[OPEN-QUESTIONS.md](OPEN-QUESTIONS.md) before treating it as permanent.

After changing application code or the Dockerfile, rebuild the image and
recreate the container to use the changes.

Gunicorn uses its threaded worker with two threads. The original single
synchronous worker was restarted by Gunicorn's watchdog when a test connection
sent no request data for 45 seconds. With the threaded worker, the same test
left the health endpoint responsive and produced no worker timeout or restart.
This verifies the reproduced idle-connection case; it is not a load test.

## Deployment status

The existing release workflow deploys merges to `main`. This branch prepares a
persistent bind mount and selects the VPS's named `wordgame` service account;
it keeps the application at its existing health endpoint.

Deployment continues to connect as `debian`. Before merging, prepare
`/srv/wordgame` owned by `debian` and `/srv/wordgame/data` owned by the
`wordgame` service account, as described in
[deployment/README.md](deployment/README.md). The workflow uploads and runs its
deployment files from `/srv/wordgame`; Compose mounts its `data` subdirectory
at `/data` inside the container. Deployment refuses to proceed if the service
account or data directory is missing. This branch makes no VPS changes itself.

See `WORDGAME-DESIGN.md` for the remaining game milestones.
