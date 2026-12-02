#! /bin/bash
set -e
echo "Deploying version $1"
cd ~/wordgame
sudo -n docker pull "ghcr.io/r3dmage/wordgame:$1"
echo "APP_VERSION=$1" > .env
sudo -n docker compose up -d
curl --fail --retry 10 --retry-all-errors --retry-delay 2 --max-time 5 http://127.0.0.1:8000/api/health