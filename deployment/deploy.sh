#! /bin/bash
set -e

echo "Deploying version $1"
cd /srv/wordgame

if ! id wordgame > /dev/null 2>&1; then
    echo "Create the VPS service account 'wordgame' before deploying." >&2
    exit 1
fi

# Resolve the named VPS account; never assume an image's IDs match the server.
WORDGAME_UID=$(id -u wordgame)
WORDGAME_GID=$(id -g wordgame)
if [ "$WORDGAME_UID" = 0 ] || [ "$WORDGAME_GID" = 0 ]; then
    echo "The wordgame service account must use a non-root user and group." >&2
    exit 1
fi

if [ ! -d data ]; then
    echo "Create /srv/wordgame/data and give wordgame write access before deploying." >&2
    exit 1
fi

sudo -n docker pull "ghcr.io/r3dmage/wordgame:$1"

printf 'APP_VERSION=%s\nWORDGAME_UID=%s\nWORDGAME_GID=%s\n' \
    "$1" "$WORDGAME_UID" "$WORDGAME_GID" > .env
sudo -n docker compose up -d
curl --fail --retry 10 --retry-all-errors --retry-delay 2 --max-time 5 http://127.0.0.1:8000/api/health
