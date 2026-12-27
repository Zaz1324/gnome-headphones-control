# SPDX-License-Identifier: AGPL-3.0-or-later
"""Moondrop Space Travel 2 (GAIA v3): noise modes.

Ported from Gadgetbridge (devices/moondrop and service/devices/moondrop,
AGPL-3.0). The protocol there has no battery, and the first Space Travel has no
noise modes either, so only the 2 and 2 Ultra are handled.
"""
from .base import SPP, Driver

HEADER = b"\xff\x04\x00"            # start, version, flags
VENDOR = b"\x00\x1d"                # Qualcomm
# command id: feature (7 bits), PDU type (2 bits), PDU id (7 bits); feature 8 is audio curation
GET_MODE = 0x1003
GET_MODE_RESPONSE = 0x1103
SET_MODE = 0x1004

SLOTS = ("off", "anc", "transparency")      # reported as an index, set as 1 << index


def encode(command, payload=b""):
    return HEADER + bytes([len(payload)]) + VENDOR + command.to_bytes(2, "big") + bytes(payload)


class Moondrop(Driver):
    id = "moondrop"
    names = r"space travel 2"
    uuids = (SPP,)
    has_battery = False
    poll_seconds = 15       # touch changes are not announced

    def __init__(self, *args):
        super().__init__(*args)
        self.buffer = bytearray()

    def start(self):
        self.poll()

    def poll(self):
        self.send(encode(GET_MODE))

    def feed(self, data):
        buf = self.buffer
        buf += data
        while True:
            start = buf.find(HEADER[0])
            if start < 0:
                buf.clear()
                return
            del buf[:start]
            if len(buf) < 8:
                return
            if buf[:3] != HEADER or buf[4:6] != VENDOR:
                del buf[:1]
                continue
            size = 8 + buf[3]
            if len(buf) < size:
                return
            command, payload = int.from_bytes(buf[6:8], "big"), bytes(buf[8:size])
            del buf[:size]
            if command == GET_MODE_RESPONSE and payload and payload[0] < len(SLOTS):
                self.report(modes=["anc", "off", "transparency"], mode=SLOTS[payload[0]])

    def set_mode(self, mode):
        self.send(encode(SET_MODE, [1 << SLOTS.index(mode)]))
        self.after(0.5, self.poll)
