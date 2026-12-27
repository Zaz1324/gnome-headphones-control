#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""compile_translations.py PO_DIR LOCALE_DIR

A small msgfmt, so that installing needs no gettext package. Reads plain
msgid/msgstr pairs, no plural forms or contexts.
"""
import ast
import pathlib
import struct
import sys

DOMAIN = "headphones-control"


def read_po(text):
    entries, key, field = {}, "", None
    for line in text.splitlines():
        word, _, rest = line.partition(" ")
        if word == "msgid":
            key, field = ast.literal_eval(rest), "id"
        elif word == "msgstr":
            entries[key], field = ast.literal_eval(rest), "str"
        elif line.startswith('"'):
            if field == "id":
                key += ast.literal_eval(line)
            else:
                entries[key] += ast.literal_eval(line)
    return {k: v for k, v in entries.items() if v}


def to_mo(entries):
    pairs = sorted((k.encode(), v.encode()) for k, v in entries.items())
    offset = 28 + 16 * len(pairs)
    tables, data = [b"", b""], b""
    for column in (0, 1):
        for pair in pairs:
            tables[column] += struct.pack("<II", len(pair[column]), offset + len(data))
            data += pair[column] + b"\0"
    head = struct.pack("<7I", 0x950412DE, 0, len(pairs), 28, 28 + 8 * len(pairs), 0, offset)
    return head + tables[0] + tables[1] + data


if __name__ == "__main__":
    source, target = map(pathlib.Path, sys.argv[1:])
    for po in sorted(source.glob("*.po")):
        mo = target / po.stem / "LC_MESSAGES" / f"{DOMAIN}.mo"
        mo.parent.mkdir(parents=True, exist_ok=True)
        mo.write_bytes(to_mo(read_po(po.read_text(encoding="utf-8"))))
