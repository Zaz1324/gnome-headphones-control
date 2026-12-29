#!/bin/sh
# Installs for the current user only; no root needed. "./install.sh remove" uninstalls.
set -eu
uuid=headphones-control@zaz1324.github.io
old=redmi-buds@omar.local     # its id before version 2.1; settings and history carry over
data="${XDG_DATA_HOME:-$HOME/.local/share}"
config="${XDG_CONFIG_HOME:-$HOME/.config}"
extensions="$data/gnome-shell/extensions"
target="$extensions/$uuid"
program="$HOME/.local/share/headphones-control"
command="$HOME/.local/bin/headphonectl"
entry="$HOME/.local/share/applications/headphones-control.desktop"
autostart="$config/autostart/headphones-control.desktop"
cd "$(dirname "$0")"

remove() {
    # Ask a running tray icon to leave before its files go.
    pkill -u "$(id -u)" -f "$program/headphonectl tray" 2>/dev/null || true
    pkill -u "$(id -u)" -f "$command tray" 2>/dev/null || true
    rm -rf "$target" "$extensions/$old" "$program"
    rm -f "$command" "$entry" "$autostart"
}

if [ "${1:-}" = remove ]; then
    gnome-extensions disable "$uuid" 2>/dev/null || true
    remove
    echo "Removed. The battery history stays in ~/.local/state/redmi-buds."
    exit
fi

if ! python3 -c 'from gi.repository import Gio' 2>/dev/null; then
    echo "PyGObject is missing. Install it, then run this again:"
    echo "  Debian, Ubuntu, Mint:  sudo apt install python3-gi"
    echo "  Fedora:                sudo dnf install python3-gobject"
    echo "  Arch, Manjaro:         sudo pacman -S python-gobject"
    echo "  openSUSE:              sudo zypper install python3-gobject"
    exit 1
fi

remove
python3 tools/stage.py / "$HOME/.local"
mkdir -p "$config/autostart"
cp "$entry" "$autostart"

if command -v gnome-shell >/dev/null 2>&1; then
    mkdir -p "$target"
    cp -r extension/. "$target"
    cp LICENSE CREDITS.md "$target"
    cp -r LICENSES "$target"
    find "$target" -name __pycache__ -prune -exec rm -rf {} +
    glib-compile-schemas "$target/schemas"
    python3 tools/compile_translations.py extension/po "$target/locale"
    rm -r "$target/po"
    # A Wayland session only discovers new extensions at login, so enable it by name.
    python3 - "$uuid" "$old" <<'PY'
import sys
from gi.repository import Gio
s = Gio.Settings.new("org.gnome.shell")
on = s.get_strv("enabled-extensions")
wanted = [u for u in on if u not in sys.argv[1:]] + [sys.argv[1]]
if wanted != on:
    s.set_strv("enabled-extensions", wanted)
s.set_strv("disabled-extensions", [u for u in s.get_strv("disabled-extensions") if u != sys.argv[1]])
Gio.Settings.sync()
PY
    echo "Installed. On GNOME, log out and back in to see it in quick settings."
    echo "On another desktop, the tray icon starts at the next login, or now with: $command tray &"
else
    echo "Installed. The tray icon starts at the next login, or now with: $command tray &"
fi
case ":$PATH:" in *":$HOME/.local/bin:"*) ;; *) echo "In a terminal, call it as $command (~/.local/bin is not in your PATH)." ;; esac
