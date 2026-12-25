#!/usr/bin/env bash
set -euo pipefail

SRC="$(cd "$(dirname "$0")" && pwd)/src"
APP="${TIMBER_HOME:-$HOME/.local/share/timber}"
BIN="$HOME/.local/bin"
APPS="$HOME/.local/share/applications"
PY=/usr/bin/python3

missing=()
command -v gcc >/dev/null || missing+=("gcc")
command -v pkg-config >/dev/null || missing+=("pkg-config")
command -v pactl >/dev/null || missing+=("pactl")
pkg-config --exists libpulse-simple 2>/dev/null || missing+=("libpulse headers")
$PY -c "import gi; gi.require_version('Gtk', '3.0')" 2>/dev/null || missing+=("PyGObject + GTK 3")
$PY -c "import cairo" 2>/dev/null || missing+=("pycairo")

if [ ${#missing[@]} -gt 0 ]; then
    echo "Missing: ${missing[*]}"
    echo "See the Setup section of README.md for the packages to install."
    exit 1
fi

$PY -c "import gi; gi.require_version('AyatanaAppIndicator3', '0.1')" 2>/dev/null ||
    echo "Note: libayatana-appindicator not found, Timber will run without a tray icon."

if pgrep -f "$APP/app/timber.py" >/dev/null; then
    "$PY" "$APP/app/timber.py" quit || true
    sleep 2
fi

echo "==> Installing Timber to $APP"
mkdir -p "$APP/app/icons" "$APP/data" "$BIN" "$APPS"
cp "$SRC"/*.py "$SRC"/engine.c "$APP/app/"
cp "$SRC"/icons/*.svg "$APP/app/icons/"

echo "==> Building the sound engine"
gcc -O3 -ffast-math -march=native -o "$APP/app/engine" "$APP/app/engine.c" \
    $(pkg-config --cflags --libs libpulse-simple) -lm

cat > "$BIN/timber" << EOF_BIN
#!/bin/sh
exec $PY "$APP/app/timber.py" "\$@"
EOF_BIN
chmod +x "$BIN/timber"

cat > "$APPS/timber.desktop" << EOF_DESKTOP
[Desktop Entry]
Name=Timber
Comment=System wide sound enhancer
Exec="$BIN/timber"
Icon=$APP/app/icons/timber.svg
Terminal=false
Type=Application
Categories=AudioVideo;Audio;
StartupWMClass=dev.ullamua.Timber
EOF_DESKTOP
update-desktop-database "$APPS" 2>/dev/null || true

echo
echo "Done. Open Timber from your app launcher or run: $BIN/timber"
