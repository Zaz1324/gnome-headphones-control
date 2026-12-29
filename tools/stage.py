#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""stage.py ROOT PREFIX [--system]

Lays out the program for every desktop under ROOT. PREFIX is where it will live
(/usr, or ~/.local). --system adds the GNOME extension for all users.
Used by install.sh and by the packages, so both contain the same files.
"""
import pathlib
import shutil
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
UUID = "headphones-control@zaz1324.github.io"
DOMAIN = "headphones-control"
NO_CACHE = shutil.ignore_patterns("__pycache__", "*.pyc")


def translations(target):
    subprocess.run([sys.executable, ROOT / "tools/compile_translations.py", ROOT / "extension/po", target], check=True)


def extension(target):
    shutil.copytree(ROOT / "extension", target, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "po"))
    translations(target / "locale")
    subprocess.run(["glib-compile-schemas", target / "schemas"], check=True)
    for name in ("LICENSE", "CREDITS.md"):
        shutil.copy(ROOT / name, target)
    shutil.copytree(ROOT / "LICENSES", target / "LICENSES")


def program(base, prefix):
    share = base / "share" / DOMAIN
    shutil.copytree(ROOT / "desktop", share, ignore=NO_CACHE)
    shutil.copytree(ROOT / "extension/helper", share / "helper", ignore=NO_CACHE)
    translations(share / "locale")
    (base / "bin").mkdir(parents=True, exist_ok=True)
    command = base / "bin/headphonectl"
    command.symlink_to(f"../share/{DOMAIN}/headphonectl")
    # Full path: ~/.local/bin is not in every session's PATH.
    text = (ROOT / "packaging/headphones-control.desktop").read_text().replace(
        "Exec=headphonectl", f"Exec={prefix}/bin/headphonectl")
    return text


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


if __name__ == "__main__":
    root, prefix = pathlib.Path(sys.argv[1]), sys.argv[2]
    base = root / prefix.lstrip("/")
    entry = program(base, prefix)
    write(base / f"share/applications/{DOMAIN}.desktop", entry)
    if "--system" in sys.argv:
        write(root / f"etc/xdg/autostart/{DOMAIN}.desktop", entry)
        extension(base / "share/gnome-shell/extensions" / UUID)
