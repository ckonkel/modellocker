#!/bin/sh
# Retake the README screenshots, the LinkedIn posters and the two videos from the current code.
# Needs only Docker. Steps: shots, posters, video (default: all three).
#
#   tools/media/make-media.sh                # everything, ~6 minutes
#   tools/media/make-media.sh shots posters  # skip the video
#
# Screenshots land in docs/ (commit them); posters in docs/brand/; videos in tools/media/out/ (upload them).
set -eu
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
M="$ROOT/tools/media"
W="$M/work"
STEPS="${*:-shots posters video}"
PY=mcr.microsoft.com/playwright/python:v1.55.0-noble
NODE=mcr.microsoft.com/playwright:v1.55.0-noble
APP=ml-media-app
NET=ml-media
mkdir -p "$W" "$M/out"

has() { case " $STEPS " in *" $1 "*) return 0 ;; esac; return 1; }
owner() { docker run --rm -v "$ROOT":/repo alpine chown -R "$(id -u):$(id -g)" "/repo/$1"; }

if has shots; then
  echo "== app with demo data"
  docker build -q -t modellocker:media "$ROOT" >/dev/null
  docker network create "$NET" >/dev/null 2>&1 || true
  docker rm -f "$APP" >/dev/null 2>&1 || true
  docker run -d --name "$APP" --network "$NET" \
    -e MODELLOCKER_RUNNER_NAME=my-pc -e MODELLOCKER_RUNNER_VRAM_GB=16 \
    -e MODELLOCKER_PUBLIC_URL=http://nas:8770 -e MODELLOCKER_UPDATE_CHECK=0 modellocker:media >/dev/null
  i=0
  until docker exec "$APP" python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/healthz')" 2>/dev/null; do
    i=$((i + 1)); [ "$i" -lt 60 ] || { docker logs "$APP"; exit 1; }; sleep 1
  done
  docker exec "$APP" python -m modellocker demo --yes
  echo "== screenshots"
  docker run --rm --network "$NET" -v "$ROOT":/repo -w /repo "$PY" \
    sh -c "pip install -q playwright==1.55.0 2>/dev/null; python tools/media/shoot.py http://$APP:8080"
  docker rm -f "$APP" >/dev/null
  owner docs; owner tools/media/work
fi

if has posters; then
  echo "== posters"
  P="$W/posters"; rm -rf "$P"; mkdir -p "$P"
  cp "$M"/posters/*.html "$M"/fonts/*.ttf "$ROOT/docs/brand/logo.svg" "$ROOT/docs/brand/wordmark.svg" "$W"/*.png "$P/"
  docker run --rm -v "$ROOT":/repo "$PY" \
    sh -c "pip install -q playwright==1.55.0 2>/dev/null; python /repo/tools/media/posters/render.py /repo/tools/media/work/posters poster fit"
  owner tools/media/work
  cp "$P/poster.png" "$ROOT/docs/brand/linkedin-post.png"
  cp "$P/fit.png" "$ROOT/docs/brand/linkedin-fit.png"
fi

if has video; then
  echo "== video"
  mkdir -p "$M/video/public"
  cp "$M"/fonts/*.ttf "$ROOT/docs/brand/logo.svg" "$ROOT/docs/brand/wordmark.svg" "$W/library.png" "$W/starter.png" "$M/video/public/"
  docker run --rm -v "$M/video":/v -w /v "$NODE" sh -c \
    "npm install --no-audit --no-fund --loglevel=error && npx remotion render src/index.ts Main out/modellocker-4x5.mp4 && npx remotion render src/index.ts Wide out/modellocker-16x9.mp4"
  owner tools/media/video
  cp "$M"/video/out/*.mp4 "$M/out/"
fi
echo "done: docs/ (screenshots), docs/brand/linkedin-*.png, tools/media/out/*.mp4"
