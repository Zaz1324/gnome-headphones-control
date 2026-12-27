# SPDX-License-Identifier: AGPL-3.0-or-later
"""EarFun earbuds (a GAIA-framed protocol): battery and noise modes.

Ported from Gadgetbridge (devices/earfun and service/devices/earfun, AGPL-3.0).
"""
import re

from .base import SPP, Driver, level

SOF = 0xFF
VERSIONS = (3, 4)
VENDOR = 0x000A
VENDORS = (0x000A, 0x001D)

BATTERY = {0x0306: "left", 0x0307: "right", 0x0317: "case"}
SET_AMBIENT = 0x0314
GET_AMBIENT = 0x0315

MODES = {0: "off", 1: "anc", 2: "transparency"}
MODE_CODES = {name: code for code, name in MODES.items()}


def encode(command, payload=b""):
    return (bytes([SOF, 4, 0, len(payload)]) + VENDOR.to_bytes(2, "big")
            + command.to_bytes(2, "big") + bytes(payload))


class EarFun(Driver):
    id = "earfun"
    names = r"earfun (air pro 4|free pro 3|air s\b)"
    uuids = (SPP,)
    poll_seconds = 30       # not known to announce touch changes

    def __init__(self, *args):
        super().__init__(*args)
        self.buffer = bytearray()
        # The Air S has neither a case reading nor noise modes.
        self.full = not re.search(r"air s\b", self.name, re.I)

    def start(self):
        self.poll()

    def poll(self):
        commands = [c for c, part in BATTERY.items() if self.full or part != "case"]
        for command in commands + ([GET_AMBIENT] if self.full else []):
            self.send(encode(command))

    def feed(self, data):
        buf = self.buffer
        buf += data
        while True:
            start = buf.find(SOF)
            if start < 0:
                buf.clear()
                return
            del buf[:start]
            if len(buf) < 8:
                return
            if buf[1] not in VERSIONS or buf[2] != 0 or int.from_bytes(buf[4:6], "big") not in VENDORS:
                del buf[:1]
                continue
            size = 8 + buf[3]
            if len(buf) < size:
                return
            command = int.from_bytes(buf[6:8], "big") & 0x7FFF     # bit 15: acknowledgement
            payload = bytes(buf[8:size])
            del buf[:size]
            self._handle(command, payload)

    def _handle(self, command, payload):
        if len(payload) < 2:
            return
        value = payload[1]
        if command in BATTERY:
            self.report_battery(**{BATTERY[command]: level(value) if value else None})   # 0: unknown
        elif command == GET_AMBIENT and self.full and value in MODES:
            self.report(modes=["anc", "off", "transparency"], mode=MODES[value])

    def set_mode(self, mode):
        self.send(encode(SET_AMBIENT, [MODE_CODES[mode]]))
        self.after(0.5, lambda: self.send(encode(GET_AMBIENT)))
