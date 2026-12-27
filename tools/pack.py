#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Builds dist/<uuid>.shell-extension.zip for extensions.gnome.org.

Leaves out what the store does not want: translation sources, install and test
files, compiled schemas (GNOME Shell compiles them when installing).
"""
import json
import pathlib
import zipfile

from compile_translations import DOMAIN, read_po, to_mo

ROOT = pathlib.Path(__file__).resolve().parent.parent
SOURCE = ROOT / "extension"
SKIPPED = {".po", ".pyc", ".compiled"}


def files():
    for path in sorted(SOURCE.rglob("*")):
        if path.is_file() and path.suffix not in SKIPPED:
            yield path.relative_to(SOURCE).as_posix(), path.read_bytes()
    for po in sorted((SOURCE / "po").glob("*.po")):
        yield f"locale/{po.stem}/LC_MESSAGES/{DOMAIN}.mo", to_mo(read_po(po.read_text(encoding="utf-8")))
    for name in ("LICENSE", "CREDITS.md", "LICENSES/GPL-3.0.txt"):
        yield name, (ROOT / name).read_bytes()


if __name__ == "__main__":
    uuid = json.loads((SOURCE / "metadata.json").read_text(encoding="utf-8"))["uuid"]
    target = ROOT / "dist" / f"{uuid}.shell-extension.zip"
    target.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in files():
            archive.writestr(name, data)
    print(target.relative_to(ROOT))
