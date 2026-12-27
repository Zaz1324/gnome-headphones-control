# SPDX-License-Identifier: AGPL-3.0-or-later
"""Nothing Ear and CMF Buds: battery and noise modes.

Ported from Gadgetbridge (service/devices/nothing and devices/nothing, AGPL-3.0).
"""
import re

from .base import Driver, level

SOF = 0x55
BATTERY_REQ, MODE_REQ, MODE_SET = 0xC007, 0xC01E, 0xF00F
BATTERY_REPLIES = (0xE001, 0xC007)
MODE_REPLIES = (0xC01E, 0xE003)

OFF, TRANSPARENCY, ADAPTIVE = 0x05, 0x07, 0x04
STRENGTHS = (0x01, 0x02, 0x03)      # high, medium, light
CODES = {"off": OFF, "transparency": TRANSPARENCY, "adaptive": ADAPTIVE}

ALL = ["anc", "adaptive", "off", "transparency"]
PLAIN = ["anc", "off", "transparency"]
# name, noise modes, whether requests are numbered
MODELS = [
    (r"^nothing ear \(1\)", PLAIN, False),
    (r"^ear \(2\)", PLAIN, False),
    (r"^nothing ear \(a\)", ["anc", "adaptive", "off"], True),
    (r"^ear \(stick\)", [], True),
    (r"^cmf buds pro 2$", PLAIN, False),
    (r"^cmf buds 2 plus", ALL, False),
    (r"^cmf buds 2a$", PLAIN, True),
    (r"^cmf buds 2$", PLAIN, False),
]


def crc16(data):
    crc = 0xFFFF
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = crc >> 1 ^ (0xA001 if crc & 1 else 0)
    return crc.to_bytes(2, "little")


class Nothing(Driver):
    id = "nothing"
    names = "|".join(pattern for pattern, _, _ in MODELS)
    uuids = ("aeac4a03-dff5-498f-843a-34487cf133eb",)
    REREAD_DELAY = 0.5      # a change is acknowledged without the new mode

    def __init__(self, *args):
        super().__init__(*args)
        self._buffer = bytearray()
        self.counter = 0
        self.strength = STRENGTHS[0]
        modes, self.numbered = next(((m, n) for p, m, n in MODELS if re.search(p, self.name, re.I)),
                                    ([], False))
        self.known = any(re.search(p, self.name, re.I) for p, _, _ in MODELS)
        self.state["modes"] = list(modes)

    def request(self, command, payload=b"", control=0x0120):
        if self.numbered:
            control |= 0x40
        frame = (bytes([SOF]) + control.to_bytes(2, "little") + command.to_bytes(2, "little")
                 + len(payload).to_bytes(2, "little") + bytes([self.counter]) + bytes(payload))
        if self.numbered:
            self.counter = (self.counter + 1) % 0xFD
        self.send(frame + crc16(frame))

    def start(self):
        self.poll()
        self.read_mode()

    def poll(self):
        self.request(BATTERY_REQ, control=0x5120)

    def read_mode(self):
        self.request(MODE_REQ)

    def set_mode(self, mode):
        code = self.strength if mode == "anc" else CODES[mode]
        self.request(MODE_SET, [1, code, 0])
        self.after(self.REREAD_DELAY, self.read_mode)

    def feed(self, data):
        self._buffer += data
        buf = self._buffer
        while buf:
            if buf[0] != SOF:
                del buf[0]
                continue
            if len(buf) < 8:
                return
            control = int.from_bytes(buf[1:3], "little")
            size = int.from_bytes(buf[5:7], "little")
            if control & 0x0F00 != 0x0100 or size > 512:     # not a headset message
                del buf[0]
                continue
            total = 8 + size + (2 if control & 0x20 else 0)
            if len(buf) < total:
                return
            # Gadgetbridge does not check incoming checksums, and its samples do not match one.
            command = int.from_bytes(buf[3:5], "little") | 0x8000
            payload = bytes(buf[8:8 + size])
            del buf[:total]
            if not control & 0x1F:                          # 0: success
                self._handle(command, payload)

    def _handle(self, command, data):
        if command in BATTERY_REPLIES:
            parts = {}
            for index, value in zip(data[1::2], data[2::2]):
                part = {2: "left", 3: "right", 4: "case"}.get(index)
                if part and len(parts) < data[0]:
                    parts[part] = level(value & 0x7F, value & 0x80)
            if parts:
                self.report_battery(**parts)
        elif command in MODE_REPLIES and len(data) >= 3 and data[0] == 1 and data[2] == 0:
            self._mode(data[1])

    def _mode(self, code):
        if code in STRENGTHS:
            mode, self.strength = "anc", code
        else:
            mode = next((m for m, c in CODES.items() if c == code), None)
        if not mode:
            return
        modes = self.state["modes"]
        if not self.known:
            modes = ALL if mode == "adaptive" or "adaptive" in modes else PLAIN
        elif mode not in modes and modes:           # the device knows better than the table
            modes = [m for m in ALL if m in modes or m == mode]
        if modes:
            self.report(mode=mode, modes=list(modes))
            self.changed = True
