#!/bin/sh
# One-command install of ModelLocker with Docker Compose:
#   curl -fsSL https://raw.githubusercontent.com/spoisseroux/modellocker/main/install.sh | sh
# Settings: MODELLOCKER_DIR (default ~/modellocker), MODELLOCKER_PORT (8770), MODELLOCKER_BIND (127.0.0.1).
# Re-running it upgrades: it pulls the newest image and keeps your .env, secrets and data.
set -eu
REPO="${MODELLOCKER_REPO:-spoisseroux/modellocker}"
REF="${MODELLOCKER_REF:-main}"
DIR="${MODELLOCKER_DIR:-$HOME/modellocker}"
RAW="https://raw.githubusercontent.com/$REPO/$REF"

say() { printf '%s\n' "$*"; }
fetch() {
  if command -v curl >/dev/null 2>&1; then curl -fsSL "$1" -o "$2"; else wget -qO "$2" "$1"; fi
}
command -v docker >/dev/null 2>&1 || { say "Docker is required: https://docs.docker.com/engine/install/"; exit 1; }
docker compose version >/dev/null 2>&1 || { say "Docker Compose v2 is required (the 'docker compose' command)."; exit 1; }

mkdir -p "$DIR/library" "$DIR/data" "$DIR/import"
cd "$DIR"
fetch "$RAW/compose.yaml" compose.yaml
if [ ! -f .env ]; then
  fetch "$RAW/.env.example" .env
  sed "s/^PUID=.*/PUID=$(id -u)/; s/^PGID=.*/PGID=$(id -g)/" .env > .env.tmp && mv .env.tmp .env
  if [ -n "${MODELLOCKER_PORT:-}" ]; then
    sed "s/^MODELLOCKER_PORT=.*/MODELLOCKER_PORT=$MODELLOCKER_PORT/" .env > .env.tmp && mv .env.tmp .env
  fi
  if [ -n "${MODELLOCKER_BIND:-}" ]; then
    sed "s/^MODELLOCKER_BIND=.*/MODELLOCKER_BIND=$MODELLOCKER_BIND/" .env > .env.tmp && mv .env.tmp .env
  fi
  if [ "$(id -u)" = 0 ]; then
    # never run the container as root: use uid 1000 and give it the folders
    sed "s/^PUID=.*/PUID=1000/; s/^PGID=.*/PGID=1000/" .env > .env.tmp && mv .env.tmp .env
    chown -R 1000:1000 "$DIR/library" "$DIR/data"
    say "Running as root: the container runs as uid 1000 instead, and owns $DIR/library and $DIR/data."
  fi
fi
if [ ! -f modellocker.env ]; then
  fetch "$RAW/modellocker.env.example" modellocker.env
  chmod 600 modellocker.env
fi
docker compose pull
docker compose up -d
port=$(sed -n 's/^MODELLOCKER_PORT=//p' .env)
say ""
say "ModelLocker is running: http://localhost:${port:-8770}"
say "Settings: $DIR/.env   Secrets (HF token, password): $DIR/modellocker.env"
say "Upgrade later by running this installer again, or: cd $DIR && docker compose pull && docker compose up -d"
