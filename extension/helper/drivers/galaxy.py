# SPDX-License-Identifier: GPL-3.0-only AND AGPL-3.0-or-later
"""Samsung Galaxy Buds: battery and noise modes.

Ported from GalaxyBudsClient (GPL-3.0: Message/SppMessage.cs, its decoders and
Model/Specifications) and checked against Gadgetbridge (service/devices/galaxy_buds).
"""
import binascii
import re

from .base import SPP, Driver, level

SOM, EOM = 0xFD, 0xDD
LEGACY_SOM, LEGACY_EOM = 0xFE, 0xEE

STATUS, EXTENDED_STATUS = 0x60, 0x61
ACK = 0x42
NOISE_UPDATE, NOISE_SET = 0x77, 0x78
AMBIENT_SET, AMBIENT_UPDATE = 0x80, 0x81
MANAGER_INFO = 0x88
ANC_SET, ANC_UPDATE = 0x98, 0x9B

NOISE_CODES = {"off": 0, "anc": 1, "transparency": 2, "adaptive": 3}
NOISE_MODELS = ("pro", "2", "2 pro", "fe", "core", "3", "3 pro", "3 fe", "4", "4 pro")
# Where the extended status keeps the charging bits: (offset, minimum revision).
CHARGING = {"2": (36, 10), "2 pro": (43, 11),
            **{m: (43, 0) for m in ("fe", "core", "3", "3 pro", "3 fe", "4", "4 pro", "on")}}


def model_of(name):
    """"" is the first Galaxy Buds, None a name that says nothing (renamed)."""
    if re.search("galaxy able", name, re.I):
        return "on"
    found = re.search(r"(?:galaxy buds|^buds)\s*(\+|live|core|on\b|pro|fe|[234](?: pro| fe)?)?", name, re.I)
    return (found[1] or "").lower() if found else None


def modes_of(model):
    if model in ("", "+"):
        return ["off", "transparency"]
    if model == "live":
        return ["anc", "off"]
    if model in NOISE_MODELS:
        adaptive = ["adaptive"] if model in ("4", "4 pro") else []
        return ["anc", *adaptive, "off", "transparency"]
    return []


class Galaxy(Driver):
    id = "galaxy"
    names = r"galaxy buds|galaxy able|^buds[234]( pro| fe)?( \(|$)"
    uuids = ("2e73a4ad-332d-41fc-90e2-16bef06523f2",    # Buds2 and newer
             "00001102-0000-1000-8000-00805f9b34fd",    # the first Galaxy Buds
             SPP)                                       # Buds+, Live, Pro
    poll_seconds = 0        # the buds push every change and cannot be asked

    def __init__(self, *args):
        super().__init__(*args)
        self.model = model_of(self.name)
        self.legacy = self.model == "" if self.model is not None else None
        self.revision = 0
        self._buffer = bytearray()
        self.state["modes"] = modes_of(self.model)

    def request(self, msg_id, payload):
        body = bytes([msg_id, *payload])
        size = len(body) + 2
        head = [LEGACY_SOM, 0, size] if self.legacy else [SOM, size, 0]
        self.send(bytes(head) + body + binascii.crc_hqx(body, 0).to_bytes(2, "little")
                  + bytes([LEGACY_EOM if self.legacy else EOM]))

    def feed(self, data):
        self._buffer += data
        buf = self._buffer
        while buf:
            if buf[0] not in (SOM, LEGACY_SOM) or self.legacy not in (None, buf[0] == LEGACY_SOM):
                del buf[0]
                continue
            if len(buf) < 3:
                return
            legacy = buf[0] == LEGACY_SOM
            size = buf[2] if legacy else (buf[1] | buf[2] << 8) & 0x3FF
            if size < 3:
                del buf[0]
                continue
            if len(buf) < size + 4:
                return
            body, crc = buf[3:size + 1], buf[size + 1:size + 3]
            if (buf[size + 3] != (LEGACY_EOM if legacy else EOM)
                    or binascii.crc_hqx(bytes(body), 0) != int.from_bytes(crc, "little")):
                del buf[0]
                continue
            del buf[:size + 4]
            self.legacy = legacy
            self._handle(body[0], bytes(body[1:]))

    def _handle(self, msg_id, data):
        if msg_id == EXTENDED_STATUS:
            self._extended(data)
        elif msg_id == STATUS:
            self._status(data)
        elif msg_id == NOISE_UPDATE and data:
            self._noise(data[0])
        elif msg_id == ANC_UPDATE and data and self.model == "live":
            self.report(mode="anc" if data[0] == 1 else "off")
        elif msg_id == AMBIENT_UPDATE and data and self.model in ("", "+"):
            self.report(mode="transparency" if data[0] == 1 else "off")
        elif msg_id == ACK and len(data) >= 2:
            if data[0] == NOISE_SET:
                self._noise(data[1])
            elif data[0] == ANC_SET and self.model == "live":
                self.report(mode="anc" if data[1] == 1 else "off")

    def _noise(self, code):
        for mode, value in NOISE_CODES.items():
            if value == code:
                if self.model is None:
                    self.report(modes=["anc", "off", "transparency"])
                if mode in self.state["modes"]:
                    self.report(mode=mode)

    def _battery(self, left, right, case, charging):
        bits = charging or 0
        self.report_battery(left=level(left, bits & 0x10) if left else None,
                            right=level(right, bits & 0x04) if right else None,
                            case=level(case, bits & 0x01) if case else None)

    def _charging(self, data, offset):
        where = CHARGING.get(self.model)
        if where and self.revision >= where[1] and len(data) > offset:
            return data[offset]
        return 0

    def _status(self, data):
        if self.legacy:
            if len(data) >= 3:
                self._battery(data[1], data[2], 0, 0)
        elif len(data) >= 7:
            self._battery(data[1], data[2], data[6], self._charging(data, 7))

    def _extended(self, data):
        if len(data) < (9 if self.legacy else 13):
            return
        self.revision = data[0]
        if self.legacy:
            self._battery(data[2], data[3], 0, 0)
        else:
            offset = CHARGING.get(self.model, (len(data),))[0]
            self._battery(data[2], data[3], data[7], self._charging(data, offset))
        if self.model == "":
            self.report(mode="transparency" if data[7] else "off")
        elif self.model == "+":
            self.report(mode="transparency" if data[8] else "off")
        elif self.model == "live":
            self.report(mode="anc" if data[12] == 1 else "off")
        elif self.model in NOISE_MODELS:
            self._noise(data[12])
        # The buds open with this message and expect the host to introduce itself.
        self.request(MANAGER_INFO, [1, 1, 34])

    def set_mode(self, mode):
        if self.model in ("", "+"):
            self.request(AMBIENT_SET, [mode == "transparency"])
            self.report(mode=mode)      # these models do not confirm it
        elif self.model == "live":
            self.request(ANC_SET, [mode == "anc"])
        else:
            self.request(NOISE_SET, [NOISE_CODES[mode]])
