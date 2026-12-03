#!/bin/bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT"

if [[ "$(uname)" != "Darwin" ]]; then
  echo "This setup is intended for macOS." >&2
  exit 1
fi
if ! command -v python3 >/dev/null; then
  echo "Install Python 3.10–3.13 first: https://www.python.org/downloads/macos/" >&2
  exit 1
fi
if ! command -v ffmpeg >/dev/null || ! command -v ffprobe >/dev/null; then
  echo "FFmpeg is required. Install it with: brew install ffmpeg" >&2
  exit 1
fi
if ! command -v swift >/dev/null; then
  echo "Install Xcode 15 or newer, then run: xcode-select --install" >&2
  exit 1
fi

python3 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -e "./engine[dev]"

cd macos
swift build

echo
echo "Setup complete. Start the application with: ./macos/Scripts/run.sh"
