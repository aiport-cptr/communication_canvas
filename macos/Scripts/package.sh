#!/bin/bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
APP="$ROOT/macos/CommunicationCanvas.app"
CONTENTS="$APP/Contents"

cd "$ROOT/macos"
swift build -c release

rm -rf "$APP"
mkdir -p "$CONTENTS/MacOS" "$CONTENTS/Resources"
cp "$ROOT/macos/.build/release/CommunicationCanvas" "$CONTENTS/MacOS/CommunicationCanvas"
cp "$ROOT/macos/Resources/Info.plist" "$CONTENTS/Info.plist"
chmod +x "$CONTENTS/MacOS/CommunicationCanvas"

if command -v codesign >/dev/null; then
  codesign --force --sign - "$APP" >/dev/null
fi

echo "$APP"
