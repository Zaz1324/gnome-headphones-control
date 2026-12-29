#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-or-later
# Builds dist/headphones-control_VERSION_all.deb. Needs dpkg-deb, glib-compile-schemas and python3.
set -eu
cd "$(dirname "$0")/.."
version=$(python3 -c 'import json; print(json.load(open("extension/metadata.json"))["version-name"])')
root=$(mktemp -d)
trap 'rm -rf "$root"' EXIT
umask 022
python3 tools/stage.py "$root" /usr --system
doc="$root/usr/share/doc/headphones-control"
mkdir -p "$doc" "$root/DEBIAN"
cp CREDITS.md README.md "$doc"
cat > "$doc/copyright" <<COPYRIGHT
Format: https://www.debian.org/doc/packaging-manuals/copyright-format/1.0/
Upstream-Name: headphones-control
Source: https://github.com/Zaz1324/gnome-headphones-control

Files: *
Copyright: Zaz1324 and contributors, see CREDITS.md
License: AGPL-3.0-or-later
 The full text is in /usr/share/gnome-shell/extensions/headphones-control@zaz1324.github.io/LICENSE.
 Some drivers are GPL-3.0; see /usr/share/common-licenses/GPL-3 and CREDITS.md.
COPYRIGHT
cat > "$root/DEBIAN/control" <<CONTROL
Package: headphones-control
Version: $version
Architecture: all
Maintainer: Zaz1324 <108582212+Zaz1324@users.noreply.github.com>
Installed-Size: $(du -sk "$root/usr" | cut -f1)
Depends: python3 (>= 3.10), python3-gi, bluez
Recommends: librsvg2-common
Section: sound
Priority: optional
Homepage: https://github.com/Zaz1324/gnome-headphones-control
Description: battery and noise control for Bluetooth headphones
 Shows the battery of the left earbud, right earbud and case, and switches
 noise cancelling and transparency on AirPods, Galaxy Buds, Sony, Soundcore,
 Nothing, FreeBuds, Redmi Buds and others, without the phone app.
 .
 Contains a tray icon for KDE Plasma, Cinnamon, XFCE, MATE, LXQt and other
 desktops, the headphonectl command, and an extension for GNOME 46 to 51.
CONTROL
printf '/etc/xdg/autostart/headphones-control.desktop\n' > "$root/DEBIAN/conffiles"
chmod 755 "$root/usr/share/headphones-control/headphonectl"
chmod -R u=rwX,go=rX "$root"
mkdir -p dist
dpkg-deb --root-owner-group --build "$root" "dist/headphones-control_${version}_all.deb"
