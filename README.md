# Wordgame

A Flask API for an asynchronous word game. Players can create a game, invite
a second player to join, and return to read the game's status and their seat.

## Run locally on Windows

Open PowerShell in the cloned repository folder. Use Python 3.12 to match the
test workflow. Run `py -3.12 --version` to check that the Windows Python
launcher can find it.

### First-time setup

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
```

Activation makes `python` use this project's virtual environment in the
current terminal. PowerShell usually shows `(.venv)` in the prompt.

### Start the app

If you're opening a new PowerShell terminal, go to the repository folder and
run `.\.venv\Scripts\Activate.ps1` again. Then start Flask:

```powershell
$env:WORDGAME_DATABASE = "data\wordgame-flask.sqlite3"
$env:WORDGAME_COOKIE_SECURE = "false"
python -m flask --app startup:create_app run
```

Flask creates the local SQLite database on first startup. The cookie setting
allows browser sessions over local HTTP.

Open [the health endpoint](http://127.0.0.1:5000/api/health). You should see
`{"status":"ok"}`. Press Ctrl+C in the Flask terminal to stop the app.

If port 5000 is already in use, add `--port 5001` to the Flask command and open
[the health endpoint on port 5001](http://127.0.0.1:5001/api/health).

If PowerShell blocks `Activate.ps1`, use `.\.venv\Scripts\python.exe` in place
of `python` in the install, Flask, and test commands.

## Run tests

From the repository folder with the virtual environment active:

```powershell
python -m unittest discover -s tests -v
```

See the [test and coverage reference](DEVELOPER-REFERENCE.md#test-and-coverage-reference)
for coverage and commands for running individual test groups.

## Run locally with Docker

With Docker running, open PowerShell in the repository folder and build the
image:

```powershell
docker build -t wordgame:local .
```

Create the data folder and run the container:

```powershell
New-Item -ItemType Directory -Force .\data | Out-Null
docker run --rm --name wordgame-local -p 127.0.0.1:8000:8000 -e WORDGAME_COOKIE_SECURE=false --mount "type=bind,source=$($PWD.Path)\data,target=/data" wordgame:local
```

Open [the Docker health endpoint](http://127.0.0.1:8000/api/health). You should
see `{"status":"ok"}`.

Press Ctrl+C to stop the container. Docker removes the container and keeps the
database at `data/wordgame.sqlite3` on your computer. After changing application
code or the Dockerfile, build the image again and rerun the container.

## Project reference

- [Developer reference](DEVELOPER-REFERENCE.md) for API behavior, application
  structure, configuration, and deployment notes.
- [Game design](WORDGAME-DESIGN.md) and [open questions](OPEN-QUESTIONS.md).
