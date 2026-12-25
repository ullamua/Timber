#!/usr/bin/env bash
set -euo pipefail

APP="${TIMBER_HOME:-$HOME/.local/share/timber}"
BIN="$HOME/.local/bin/timber"
DESKTOP="$HOME/.local/share/applications/timber.desktop"

if pgrep -f "$APP/app/timber.py" >/dev/null; then
    /usr/bin/python3 "$APP/app/timber.py" quit || true
    sleep 2
fi

rm -f "$BIN" "$DESKTOP"
rm -rf "$APP/app"

if [ "${1:-}" = "--purge" ]; then
    rm -rf "$APP/data"
    rmdir "$APP" 2>/dev/null || true
    echo "Timber and its settings are removed."
else
    echo "Timber is removed. Your settings are still in $APP/data"
fi
