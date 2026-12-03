#!/bin/bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
APP="$ROOT/macos/CommunicationCanvas.app"
CONTENTS="$APP/Contents"

cd "$ROOT/macos"
BUILD_LOG="$(mktemp "${TMPDIR:-/tmp}/communication-canvas-build.XXXXXX")"
trap 'rm -f "$BUILD_LOG"' EXIT

if swift build -c release 2>&1 | tee "$BUILD_LOG"; then
  :
else
  BUILD_STATUS="${PIPESTATUS[0]}"
  DIAGNOSTIC_COUNT=0
  while IFS= read -r DIAGNOSTIC; do
    DIAGNOSTIC_COUNT=$((DIAGNOSTIC_COUNT + 1))
    if [[ "$DIAGNOSTIC" =~ ^(.*):([0-9]+):([0-9]+):[[:space:]]error:[[:space:]](.*)$ ]]; then
      FILE="${BASH_REMATCH[1]#$ROOT/}"
      LINE="${BASH_REMATCH[2]}"
      MESSAGE="${BASH_REMATCH[4]}"
    else
      FILE=""
      LINE="1"
      MESSAGE="$DIAGNOSTIC"
    fi
    MESSAGE="${MESSAGE//'%'/'%25'}"
    MESSAGE="${MESSAGE//$'\r'/}"
    printf '::error file=%s,line=%s::%s\n' "$FILE" "$LINE" "$MESSAGE"
  done < <(grep -E 'error:' "$BUILD_LOG" || true)
  if (( DIAGNOSTIC_COUNT == 0 )); then
    printf '::error::Swift build failed with exit code %s; see the job log.\n' "$BUILD_STATUS"
  fi
  exit "$BUILD_STATUS"
fi

rm -rf "$APP"
mkdir -p "$CONTENTS/MacOS" "$CONTENTS/Resources"
cp "$ROOT/macos/.build/release/CommunicationCanvas" "$CONTENTS/MacOS/CommunicationCanvas"
cp "$ROOT/macos/Resources/Info.plist" "$CONTENTS/Info.plist"
chmod +x "$CONTENTS/MacOS/CommunicationCanvas"

if command -v codesign >/dev/null; then
  codesign --force --sign - "$APP" >/dev/null
fi

echo "$APP"
