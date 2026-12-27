# SPDX-License-Identifier: AGPL-3.0-or-later
"""Sony headphones, protocol v1 and v2: battery and ambient sound control.

Ported from Gadgetbridge (AGPL-3.0): service/devices/sony/headphones and
devices/sony/headphones (capabilities per model from the coordinators).
"""
import re

from .base import Driver, level

UUID_V1 = "96cc203e-5068-46ad-b32d-e316f5e069ba"
UUID_V2 = "956c7b26-d49a-4ba8-b03f-b17d393cb6e2"

HEADER, TRAILER, ESCAPE = 0x3E, 0x3C, 0x3D
ACK, COMMAND_1, COMMAND_2 = 0x01, 0x0C, 0x0E

AMBIENT_GET, AMBIENT_RET, AMBIENT_SET, AMBIENT_NOTIFY = 0x66, 0x67, 0x68, 0x69
BATTERY = {                 # version: (request, replies, type codes)
    1: (0x10, (0x11, 0x13), {"single": 0x00, "dual": 0x01, "dual2": 0x01, "case": 0x02}),
    2: (0x22, (0x23, 0x25), {"single": 0x00, "dual": 0x09, "dual2": 0x01, "case": 0x0A}),
}

SINGLE, DUAL, DUAL2 = ("single",), ("dual", "case"), ("dual2", "case")
# (name, batteries, ambient control: None / "asc" / "asc2" / "wind", has noise cancelling)
MODELS = (
    (r"WH-1000XM[234]", SINGLE, "wind", True),
    (r"WH-1000XM[56]|WH-CH720N", SINGLE, "asc", True),
    (r"^Sony ULT|ULT WEAR", SINGLE, "asc2", True),
    (r"WI-SP600N", SINGLE, "wind", True),
    (r"WI-C100", SINGLE, None, False),
    (r"WF-1000XM[34]", DUAL, "wind", True),
    (r"WF-1000XM5|WF-SP800N|LinkBuds S", DUAL, "asc", True),
    (r"^LinkBuds$", DUAL, None, False),
    (r"WF-C500", ("dual2",), None, False),
    (r"WF-C510", DUAL2, "asc2", False),
    (r"WF-C700N|WF-C710N$", DUAL2, "asc2", True),
)


def encode(msg_type, seq, payload=b""):
    body = bytes([msg_type, seq]) + len(payload).to_bytes(4, "big") + bytes(payload)
    out = bytearray([HEADER])
    for b in body + bytes([sum(body) & 0xFF]):
        out += bytes([ESCAPE, b & 0xEF]) if b in (HEADER, TRAILER, ESCAPE) else bytes([b])
    return bytes(out + bytes([TRAILER]))


def decode(raw):
    """(type, seq, payload) from the bytes between header and trailer, or None."""
    body = bytearray()
    escaped = False
    for b in raw:
        if escaped:
            body.append(b | 0x10)
            escaped = False
        elif b == ESCAPE:
            escaped = True
        else:
            body.append(b)
    if escaped or len(body) < 7 or sum(body[:-1]) & 0xFF != body[-1]:
        return None
    if int.from_bytes(body[2:6], "big") != len(body) - 7:
        return None
    return body[0], body[1], bytes(body[6:-1])


class Sony(Driver):
    id = "sony"
    names = r"^(?!LE_).*(?:%s)" % "|".join(model[0] for model in MODELS)
    uuids = (UUID_V2, UUID_V1)
    poll_seconds = 0            # battery changes are pushed
    INIT_RETRY = 1.25           # the first init request is sometimes ignored
    REREAD_DELAY = 0.5

    def __init__(self, *args):
        super().__init__(*args)
        self.model = next((m for m in MODELS if re.search(m[0], self.name, re.I)), None)
        self.version = None
        self.seq = 0
        self.pending = 0
        self.queue = []
        self.retries = 0
        self.wind = False           # set format with wind noise reduction
        self.subtype = None         # v2 ambient control variant
        self.focus = 0
        self.ambient = None         # ambient sound level, 0..20
        self._buffer = b""

    # -- transport -------------------------------------------------------------
    def _send(self, payload):
        self.send(encode(COMMAND_1, self.seq, payload))

    def start(self):
        self.pending += 1
        self._send(b"\x00\x00")
        self.after(self.INIT_RETRY, self._retry)

    def _retry(self):
        if self.version is None and self.retries < 2:
            self.retries += 1
            self.pending -= 1
            self.start()

    def feed(self, data):
        self._buffer += data
        while True:
            end = self._buffer.find(TRAILER)
            if end < 0:
                break
            start = self._buffer.rfind(HEADER, 0, end)
            frame = decode(self._buffer[start + 1:end]) if start >= 0 else None
            self._buffer = self._buffer[end + 1:]
            if frame:
                self._message(*frame)
        if len(self._buffer) > 2048:
            self._buffer = b""

    def _message(self, kind, seq, data):
        if kind == ACK:
            if seq == self.seq:
                return
            self.seq = seq
            self.pending -= 1
            if self.queue:
                self._send(self.queue.pop(0))
            return
        if kind not in (COMMAND_1, COMMAND_2) or not data:
            return
        init = kind == COMMAND_1 and data[0] == 0x01
        # The length of the init reply tells the protocol version.
        if self.version is None and not (init and len(data) in (4, 8)):
            return
        self.send(encode(ACK, (1 - seq) & 0xFF))
        if self.version is None:
            self.version = 1 if len(data) == 4 else 2
            self._enqueue_queries()
        elif kind == COMMAND_1:
            if data[0] in BATTERY[self.version][1]:
                self._battery(data)
            elif data[0] in (AMBIENT_RET, AMBIENT_NOTIFY):
                self._ambient(data)

    def _enqueue_queries(self):
        request, _, codes = BATTERY[self.version]
        if self.model:
            _, batteries, control, _ = self.model
        else:                   # unknown model: ask for everything, see what answers
            batteries = ("single", "dual", "case") if self.version == 1 else tuple(codes)
            control = "unknown"
        self.queue += [bytes([request, codes[b]]) for b in batteries]
        if control:
            self.wind = control == "wind"
            if self.version == 2 and control != "unknown":
                self.subtype = 0x15 if control == "asc" else 0x17
            self.queue += self._ambient_queries()
        if self.pending == 0 and self.queue:
            self._send(self.queue.pop(0))

    def _ambient_queries(self):
        if self.version == 1:
            return [bytes([AMBIENT_GET, 0x02])]
        subtypes = (self.subtype,) if self.subtype else (0x15, 0x17)
        return [bytes([AMBIENT_GET, s]) for s in subtypes]

    # -- decoding ---------------------------------------------------------------
    def _battery(self, data):
        codes = BATTERY[self.version][2]
        if len(data) < 4:
            return
        if data[1] in (codes["single"], codes["case"]):
            reading = level(data[2], data[3] == 1)
            if reading:
                self.report_battery(**{"single" if data[1] == codes["single"] else "case": reading})
        elif data[1] in (codes["dual"], codes["dual2"]) and len(data) >= 6:
            # 0 means that earbud is not there.
            parts = {part: level(data[i], data[i + 1] == 1)
                     for part, i in (("left", 2), ("right", 4)) if data[i]}
            self.report_battery(**{part: r for part, r in parts.items() if r})

    def _ambient(self, data):
        if self.model and not self.model[2]:
            return
        parsed = self._parse_v1(data) if self.version == 1 else self._parse_v2(data)
        if not parsed or data[-2] not in (0, 1) or data[-1] > 20:
            return
        mode, wind = parsed
        focus, ambient = data[-2], data[-1]
        # Only ambient sound mode carries the user's real level.
        if mode == "transparency" or (self.ambient is None and ambient):
            self.focus, self.ambient = focus, ambient
        settable = True
        if not self.model:
            self.wind = wind
            if self.version == 2:
                settable = data[1] in (0x15, 0x17)
                self.subtype = data[1] if settable else None
        anc = self.model[3] if self.model else True
        modes = ["anc", "off", "transparency"] if anc else ["off", "transparency"]
        self.report(mode=mode, modes=modes if settable else [])

    @staticmethod
    def _parse_v1(data):
        """(mode, has wind noise reduction) or None. Wind reduction counts as anc."""
        if len(data) != 8 or data[2] not in (0, 1):
            return None
        wind = data[3] == 0x02
        if data[2] == 0:
            return "off", wind
        table = {0x00: {0: "transparency", 1: "anc"},
                 0x02: {0: "transparency", 1: "anc", 2: "anc"}}
        mode = table.get(data[3], {}).get(data[4])
        return (mode, wind) if mode else None

    @staticmethod
    def _parse_v2(data):
        if not 6 <= len(data) <= 8 or data[1] not in (0x15, 0x17, 0x22) or data[3] not in (0, 1):
            return None
        wind = data[1] == 0x17 and len(data) > 7
        if data[3] == 0:
            return "off", wind
        if wind:
            if data[5] in (0x03, 0x05):
                return "anc", wind
            if data[5] != 0x02:
                return None
        elif data[1] == 0x22:
            return "transparency", wind
        mode = {0: "anc", 1: "transparency"}.get(data[4])
        return (mode, wind) if mode else None

    # -- commands ---------------------------------------------------------------
    def set_mode(self, mode):
        if self.version is None or mode not in self.state["modes"]:
            return
        ambient = 1 if self.ambient is None else self.ambient      # 1: the source's default
        if self.version == 1:
            payload = [AMBIENT_SET, 0x02, 0x00 if mode == "off" else 0x11]
            if self.wind:
                payload += [0x02, 2 if mode == "anc" else 0]
            else:
                payload += [0x00, int(mode == "anc")]
            payload += [0x01, self.focus, 0 if mode == "anc" else ambient]
        else:
            payload = [AMBIENT_SET, self.subtype, 0x01, int(mode != "off"), int(mode == "transparency")]
            if self.wind:
                payload.append(0x02)
            payload += [self.focus, ambient]
        self.pending += 1
        self._send(bytes(payload))
        self.after(self.REREAD_DELAY, self._reread)

    def _reread(self):
        self.pending += 1
        self._send(self._ambient_queries()[0])
