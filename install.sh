#!/bin/sh
# Installs for the current user only; no root needed. "./install.sh remove" uninstalls.
set -eu
uuid=redmi-buds@omar.local
target="${XDG_DATA_HOME:-$HOME/.local/share}/gnome-shell/extensions/$uuid"
cd "$(dirname "$0")"

if [ "${1:-}" = remove ]; then
    gnome-extensions disable "$uuid" 2>/dev/null || true
    rm -rf "$target"
    echo "Removed. The battery history stays in ~/.local/state/redmi-buds."
    exit
fi

rm -rf "$target"
mkdir -p "$target"
cp -r extension/. "$target"
cp LICENSE CREDITS.md "$target"
cp -r LICENSES "$target"
find "$target" -name __pycache__ -prune -exec rm -rf {} +
glib-compile-schemas "$target/schemas"
python3 tools/compile_translations.py extension/po "$target/locale"
rm -r "$target/po"
# A Wayland session only discovers new extensions at login, so enable it by name.
python3 - "$uuid" <<'PY'
import sys
from gi.repository import Gio
s = Gio.Settings.new("org.gnome.shell")
on = s.get_strv("enabled-extensions")
if sys.argv[1] not in on:
    s.set_strv("enabled-extensions", on + [sys.argv[1]])
s.set_strv("disabled-extensions", [u for u in s.get_strv("disabled-extensions") if u != sys.argv[1]])
Gio.Settings.sync()
PY
echo "Installed. Log out and back in to see it in quick settings."
