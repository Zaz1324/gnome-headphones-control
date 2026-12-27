# SPDX-License-Identifier: AGPL-3.0-or-later
"""OPPO Enco and realme Buds: battery and noise modes.

Ported from Gadgetbridge (service/devices/oppo, devices/oppo and devices/realme,
AGPL-3.0). It has no OnePlus model, so OnePlus names are not claimed.
"""
import re

from .base import SPP, Driver, level

PREAMBLE = 0xAA
MAX_FRAME = 2048
BATTERY_REQ, BATTERY_RET = 0x0106, 0x8106
SUBSCRIBE, NOTIFY = 0x0205, 0x0204
ANC_REQ, ANC_RET = 0x010C, 0x810C
ANC_SET = 0x0404
REPLY = 0x8000

OFF, TRANSPARENCY, ON = 0x01, 0x02, 0x08
LEVELS = (0x08, 0x10, 0x04, 0x20)       # high, normal, low, dynamic (High equals ON)
MODE_CODES = {"off": OFF, "transparency": TRANSPARENCY}
MODES = ["anc", "off", "transparency"]

WITH_ANC = r"realme buds (air6 pro|t200)"
WITHOUT_ANC = r"enco air2?$|enco buds2$|realme buds t1[01]0$"


class Oppo(Driver):
    id = "oppo"
    names = r"oppo enco|realme buds"
    uuids = ("0000079a-d102-11e1-9b23-00025b00a5a5", SPP)
    REPLY_TIMEOUT = 2       # one request at a time, as Gadgetbridge does

    def __init__(self, *args):
        super().__init__(*args)
        self._buffer = bytearray()
        self.seq = 0
        self.queue = []
        self.pending = None
        self.strength = LEVELS[0]
        self.anc = not re.search(WITHOUT_ANC, self.name, re.I)
        if re.search(WITH_ANC, self.name, re.I):
            self.state["modes"] = list(MODES)

    # -- sending --------------------------------------------------------------
    def request(self, command, payload=b""):
        self.queue.append((command, bytes(payload)))
        if not self.pending:
            self._next()

    def _next(self):
        self.pending = None
        if not self.queue:
            return
        command, payload = self.queue.pop(0)
        body = (b"\0\0" + command.to_bytes(2, "little") + bytes([self.seq])
                + len(payload).to_bytes(2, "little") + payload)
        self.seq = (self.seq + 1) & 0xFF
        token = self.pending = (command, object())
        size, length = len(body), bytearray()
        while True:                                     # LEB128
            length.append(size & 0x7F | (0x80 if size > 0x7F else 0))
            size >>= 7
            if not size:
                break
        self.send(bytes([PREAMBLE]) + length + body)
        self.after(self.REPLY_TIMEOUT, lambda: self.pending is token and self._next())

    def start(self):
        self.request(BATTERY_REQ)
        if self.anc:
            self.request(ANC_REQ, [1, 1])
        # 1: battery, 2: in-ear status, 3: noise mode
        self.request(SUBSCRIBE, [9, 1, 2] + ([3] if self.anc else []))

    def poll(self):
        self.request(BATTERY_REQ)

    def set_mode(self, mode):
        code = self.strength if mode == "anc" else MODE_CODES[mode]
        self.request(ANC_SET, [1, 1, code])
        self.request(ANC_REQ, [1, 1])       # refused when not worn: show what really is

    # -- receiving ------------------------------------------------------------
    def feed(self, data):
        self._buffer += data
        buf = self._buffer
        while buf:
            if buf[0] != PREAMBLE:
                del buf[0]
                continue
            size, i = 0, 1
            while i < len(buf) and i < 3:
                size |= (buf[i] & 0x7F) << 7 * (i - 1)
                i += 1
                if not buf[i - 1] & 0x80:
                    break
            else:
                if i < 3:
                    return
                del buf[0]
                continue
            if not 7 <= size <= MAX_FRAME:
                del buf[0]
                continue
            if len(buf) < i + size:
                return
            body = bytes(buf[i:i + size])
            del buf[:i + size]
            if int.from_bytes(body[5:7], "little") == size - 7:
                self._handle(int.from_bytes(body[2:4], "little"), body[7:])

    def _handle(self, command, data):
        if command == BATTERY_RET and data[:1] == b"\0":
            self._battery(data)
        elif command == ANC_RET and data[:1] == b"\0":
            if self._mode(data):
                self.changed = True
        elif command == NOTIFY and data[:1] == b"\x01":
            self._battery(data)
        elif command == NOTIFY and data[:1] == b"\x03":
            self._mode(data)
        if self.pending and command == self.pending[0] | REPLY:
            self._next()

    def _battery(self, data):
        parts = {1: None, 2: None, 3: None}
        for index, value in zip(data[2::2], data[3::2]):
            if index in parts and not (index == 3 and value & 0x7F == 0):
                parts[index] = level(value & 0x7F, value & 0x80)
        if any(parts.values()):
            self.report_battery(left=parts[1], right=parts[2], case=parts[3])

    def _mode(self, data):
        """[status or type 3, 1 (mode), (1), value]; True if it named a mode."""
        if len(data) not in (3, 4) or data[1] != 1:
            return False
        value = data[-1]
        if value == OFF:
            mode = "off"
        elif value == TRANSPARENCY:
            mode = "transparency"
        elif value in LEVELS:
            mode, self.strength = "anc", value
        else:
            return False
        self.report(mode=mode, modes=list(MODES))
        return True
