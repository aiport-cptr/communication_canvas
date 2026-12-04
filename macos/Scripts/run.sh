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

# Python on macOS does not always find a CA bundle automatically. Respect an
# explicitly configured bundle; otherwise use the one shipped with certifi.
if [[ -z "${SSL_CERT_FILE:-}" && -z "${REQUESTS_CA_BUNDLE:-}" ]]; then
  CERTIFICATE_FILE="$("$ROOT/.venv/bin/python" -c 'import certifi; print(certifi.where())' 2>/dev/null || true)"
  if [[ -f "$CERTIFICATE_FILE" ]]; then
    export SSL_CERT_FILE="$CERTIFICATE_FILE"
    export REQUESTS_CA_BUNDLE="$CERTIFICATE_FILE"
  fi
fi

exec "$APP/Contents/MacOS/CommunicationCanvas"
