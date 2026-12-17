#!/usr/bin/env bash
set -euo pipefail

# Auto-pull & rebuild script for Financy on a home server.
# Usage:
#   ./deploy.sh           # Pulls and rebuilds only if origin/<branch> has new commits
#   ./deploy.sh --force   # Forces rebuild & restart even if already up to date

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

BRANCH="${FINANCY_BRANCH:-main}"
FORCE="${1:-}"

if ! command -v git >/dev/null 2>&1; then
  echo "[deploy] ERROR: git is not installed."
  exit 1
fi

if ! docker compose version >/dev/null 2>&1; then
  echo "[deploy] ERROR: docker compose is not available."
  exit 1
fi

echo "[deploy] Checking origin/${BRANCH} at $(date -u '+%Y-%m-%d %H:%M:%S UTC')..."
git fetch origin "$BRANCH" --quiet

LOCAL_SHA="$(git rev-parse HEAD)"
REMOTE_SHA="$(git rev-parse "origin/${BRANCH}")"

if [ "$LOCAL_SHA" = "$REMOTE_SHA" ] && [ "$FORCE" != "--force" ]; then
  echo "[deploy] Already up to date (${LOCAL_SHA:0:7}). Nothing to do."
  exit 0
fi

echo "[deploy] Updating ${LOCAL_SHA:0:7} -> ${REMOTE_SHA:0:7}..."
git pull --ff-only origin "$BRANCH"

echo "[deploy] Rebuilding & restarting Docker Compose services (installs updated requirements.txt, migrates, collectstatic)..."
docker compose up -d --build

echo "[deploy] Cleaning up dangling Docker images..."
docker image prune -f >/dev/null 2>&1 || true

echo "[deploy] Deployment complete (${REMOTE_SHA:0:7})."
