# SPDX-License-Identifier: GPL-3.0-only AND AGPL-3.0-or-later
"""HUAWEI FreeBuds and HONOR Earbuds: battery and noise modes.

Ported from OpenFreebuds (GPL-3.0, driver/huawei); the per-part charging flags
follow Gadgetbridge (GetBatteryLevelRequest, AGPL-3.0).
"""
import binascii
import re

from .base import SPP, Driver, level

BATTERY_READ, BATTERY_NOTIFY = b"\x01\x08", b"\x01\x27"
STATE_NOTIFY = b"\x2b\x03"
ANC_WRITE, ANC_READ = b"\x2b\x04", b"\x2b\x2a"
MODE_CODES = {"off": 0, "anc": 1, "transparency": 2}
# OpenFreebuds gives these no noise handler.
WITHOUT_ANC = r"freebuds 3$|freebuds se( 2)?$|freeclip 2"
EXPLICIT_LEVEL = r"earbuds x10 pro"     # wants a cancellation level, not "keep"
DYNAMIC = 3
CHANNEL_16 = r"freebuds (4i|5i|se)$|freelace pro$|earbuds 2( se| lite)?$"


def encode(command, parameters):
    body = b"\0" + command + b"".join(bytes([tag, len(value)]) + bytes(value) for tag, value in parameters)
    frame = b"Z" + len(body).to_bytes(2, "big") + body
    return frame + binascii.crc_hqx(frame, 0).to_bytes(2, "big")


def tlvs(data):
    values, i = {}, 0
    while i + 2 <= len(data):
        end = i + 2 + data[i + 1]
        if end <= len(data):
            values[data[i]] = data[i + 2:end]
        i = end
    return values


class Huawei(Driver):
    id = "huawei"
    names = r"freebuds|freeclip|freelace|honor earbuds|荣耀earbuds"
    uuids = (SPP,)
    RETRY_DELAY = 3         # a first request is sometimes ignored

    def __init__(self, *args):
        super().__init__(*args)
        self._buffer = bytearray()
        self.anc = not re.search(WITHOUT_ANC, self.name, re.I)
        self.cancel_level = None
        self.tries = 0

    @classmethod
    def channel_hints(cls, name, service):
        # OpenFreebuds never asks the device, it knows these two channels.
        return (16, 1) if re.search(CHANNEL_16, name, re.I) else (1, 16)

    def start(self):
        self.tries += 1
        if not self.ready:
            self.poll()
        if self.anc and self.state["mode"] is None:
            self.read_mode()
        if self.tries < 3:
            self.after(self.RETRY_DELAY, lambda: self.ready and self.state["mode"] or self.start())

    def poll(self):
        self.send(encode(BATTERY_READ, [(1, b""), (2, b""), (3, b"")]))

    def read_mode(self):
        self.send(encode(ANC_READ, [(1, b""), (2, b"")]))

    def set_mode(self, mode):
        code = MODE_CODES[mode]
        strength = 0 if mode == "off" else 0xFF
        if mode == "anc" and re.search(EXPLICIT_LEVEL, self.name, re.I):
            strength = DYNAMIC if self.cancel_level is None else self.cancel_level
        self.send(encode(ANC_WRITE, [(1, bytes([code, strength]))]))

    def feed(self, data):
        self._buffer += data
        buf = self._buffer
        while buf:
            if buf[0] != 0x5A:
                del buf[0]
                continue
            if len(buf) < 4:
                return
            size = int.from_bytes(buf[1:3], "big")
            if buf[3] != 0 or not 3 <= size <= 1024:
                del buf[0]
                continue
            if len(buf) < size + 5:
                return
            frame = bytes(buf[:size + 5])
            if binascii.crc_hqx(frame[:-2], 0) != int.from_bytes(frame[-2:], "big"):
                del buf[0]
                continue
            del buf[:size + 5]
            self._handle(frame[4:6], tlvs(frame[6:-2]))

    def _handle(self, command, values):
        if command in (BATTERY_READ, BATTERY_NOTIFY):
            self._battery(values)
        elif command == ANC_READ:
            self._mode(values.get(1, b""))
        elif command == ANC_WRITE:
            self.read_mode()        # accepted or not, show what the buds now do
        elif command == STATE_NOTIFY and len(values.get(1, b"")) == 1 and self.anc:
            self.read_mode()

    def _battery(self, values):
        parts, total = values.get(2, b""), values.get(1, b"")
        flags = values.get(3, b"")
        if len(parts) == 3 and any(parts):
            charging = flags if len(flags) == 3 else b"\0\0\0"
            readings = [level(v, c == 1) if v else None for v, c in zip(parts, charging)]
            self.report_battery(left=readings[0], right=readings[1], case=readings[2])
        elif len(total) == 1:
            self.report_battery(single=level(total[0], 1 in flags))

    def _mode(self, state):
        """[level, mode]"""
        if len(state) != 2 or not self.anc:
            return
        strength, code = state
        # An "off" answer may seed the level but never replaces a known one.
        if strength <= DYNAMIC and (code == 1 or code == 0 and self.cancel_level is None):
            self.cancel_level = strength
        for mode, value in MODE_CODES.items():
            if value == code:
                self.report(mode=mode, modes=["anc", "off", "transparency"])
                self.changed = True
