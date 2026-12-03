#!/bin/bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
if [[ ! -x "$ROOT/.venv/bin/python" ]]; then
  echo "Run ./macos/Scripts/setup.sh first." >&2
  exit 1
fi

APP="$(bash "$ROOT/macos/Scripts/package.sh" | tail -n 1)"
export CANVAS_PYTHON="$ROOT/.venv/bin/python"
export CANVAS_ENGINE_ROOT="$ROOT/engine"
export PYTHONUNBUFFERED=1
exec "$APP/Contents/MacOS/CommunicationCanvas"
