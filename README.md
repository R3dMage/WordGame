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

## How the app works

In `app.py`, `Flask(__name__)` creates the application. The line
`@app.get("/api/health")` connects GET requests at that path to `health()`.
The function returns a Python dictionary, which Flask converts into JSON.
There are no HTML templates needed for this endpoint.

This follows Flask's [minimal application and JSON response documentation](https://flask.palletsprojects.com/en/stable/quickstart/).

## Deployment status

This is the local starting point. The VPS has not been changed by this setup.
The local command runs Flask's development server. The planned VPS deployment
uses Gunicorn inside Docker, with Caddy forwarding `/api/*` requests to it.
See `WORDGAME-DESIGN.md` for the milestones.
