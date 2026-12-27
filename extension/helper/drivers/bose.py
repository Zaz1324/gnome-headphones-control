# SPDX-License-Identifier: AGPL-3.0-or-later
"""Bose (BMAP over the serial port service): battery, and noise reduction on QC 35.

Ported from Gadgetbridge (AGPL-3.0): service/devices/bose and devices/bose.
The NC 700 only has a numeric noise cancelling level there, with no known
"off" or "transparency" value, so it gets no modes.
"""
import re

from .base import SPP, Driver, level

PRODUCT_INFO, SETTINGS, STATUS, NOTIFICATION = 0x00, 0x01, 0x02, 0x09
OP_GET, OP_SETGET, OP_STATUS = 0x01, 0x02, 0x03
ANR, BATTERY = 0x06, 0x02

# Wire values: 0 off, 1 high, 2 wind, 3 low.
ANR_OFF, ANR_HIGH = 0, 1


def frame(block, function, operator, payload=b""):
    return bytes([block, function, operator, len(payload)]) + bytes(payload)


class Bose(Driver):
    id = "bose"
    names = r"Bose (?:QC ?35|NC 700)"
    uuids = (SPP,)

    def __init__(self, *args):
        super().__init__(*args)
        self.has_anr = bool(re.search(r"QC ?35", self.name, re.I))
        self.anr_level = ANR_HIGH
        self._buffer = b""

    def start(self):
        self.send(frame(PRODUCT_INFO, 0x01, OP_GET))
        # Ask to be told about changes (the source's block mask).
        self.send(frame(NOTIFICATION, 0x02, OP_SETGET, b"\x01\x37"))
        self.poll()
        if self.has_anr:
            self.send(frame(SETTINGS, ANR, OP_GET))

    def poll(self):
        self.send(frame(STATUS, BATTERY, OP_GET))

    def feed(self, data):
        self._buffer += data
        while len(self._buffer) >= 4:
            end = 4 + self._buffer[3]
            if len(self._buffer) < end:
                return
            block, function, operator = self._buffer[0], self._buffer[1], self._buffer[2] & 0x0F
            body, self._buffer = self._buffer[4:end], self._buffer[end:]
            if operator != OP_STATUS or not body:
                continue
            if (block, function) == (STATUS, BATTERY):
                reading = level(body[0])
                if reading:
                    self.report_battery(single=reading)
            elif (block, function) == (SETTINGS, ANR) and self.has_anr and body[0] <= 3:
                if body[0] != ANR_OFF:
                    self.anr_level = body[0]
                self.report(mode="off" if body[0] == ANR_OFF else "anc", modes=["anc", "off"])

    def set_mode(self, mode):
        if mode in self.state["modes"]:
            value = ANR_OFF if mode == "off" else self.anr_level
            self.send(frame(SETTINGS, ANR, OP_SETGET, bytes([value])))
