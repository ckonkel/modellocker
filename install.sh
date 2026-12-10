#!/bin/sh
# One-command install of ai-library with Docker Compose:
#   curl -fsSL https://raw.githubusercontent.com/OWNER/ai-library/main/install.sh | sh
# Settings: AI_LIBRARY_DIR (default ~/ai-library), AI_LIBRARY_PORT (8770), AI_LIBRARY_BIND (127.0.0.1).
# Re-running it upgrades: it pulls the newest image and keeps your .env, secrets and data.
set -eu
REPO="${AI_LIBRARY_REPO:-OWNER/ai-library}"
REF="${AI_LIBRARY_REF:-main}"
DIR="${AI_LIBRARY_DIR:-$HOME/ai-library}"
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
  [ -n "${AI_LIBRARY_PORT:-}" ] && sed "s/^AI_LIBRARY_PORT=.*/AI_LIBRARY_PORT=$AI_LIBRARY_PORT/" .env > .env.tmp && mv .env.tmp .env
  [ -n "${AI_LIBRARY_BIND:-}" ] && sed "s/^AI_LIBRARY_BIND=.*/AI_LIBRARY_BIND=$AI_LIBRARY_BIND/" .env > .env.tmp && mv .env.tmp .env
  [ "$(id -u)" = 0 ] && say "Note: running as root, so the container will too. Set PUID/PGID in $DIR/.env to a normal user."
fi
if [ ! -f ai-library.env ]; then
  fetch "$RAW/ai-library.env.example" ai-library.env
  chmod 600 ai-library.env
fi
docker compose pull
docker compose up -d
port=$(sed -n 's/^AI_LIBRARY_PORT=//p' .env)
say ""
say "ai-library is running: http://localhost:${port:-8770}"
say "Settings: $DIR/.env   Secrets (HF token, password): $DIR/ai-library.env"
say "Upgrade later by running this installer again, or: cd $DIR && docker compose pull && docker compose up -d"
