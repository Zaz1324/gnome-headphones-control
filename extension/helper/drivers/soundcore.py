# SPDX-License-Identifier: AGPL-3.0-or-later
"""Anker Soundcore earbuds and headphones: battery and noise modes.

Ported from Gadgetbridge (devices/soundcore and service/devices/soundcore,
AGPL-3.0). Speakers are left out.
"""
import re
from dataclasses import dataclass

from .base import SPP, Driver, level

HOST, DEVICE = b"\x08\xee\x00\x00\x00", b"\xff\x09\x00\x00\x01"

CMD_DEVICE_INFO = 0x0101
CMD_EXTENDED_INFO = 0x0105
CMD_SESSION_INIT = 0x8105
CMD_BATTERY = 0x0301
CMD_CHARGING = 0x0401
CMD_AUDIO_MODE = 0x0106
CMD_SET_AUDIO_MODE = 0x8106

CODES = {"anc": 0, "adaptive": 0, "transparency": 1, "off": 2}
NAMES = {0: "anc", 1: "transparency", 2: "off"}

NONE = ()
ANC = ("anc", "off")
AMBIENT = ("anc", "off", "transparency")
LEVELS = (0x00, 0x10, 0x20, 0x30)       # noise cancelling strength bytes, index 1..n


@dataclass(frozen=True)
class Model:
    code: str                   # part number, also names the RFCOMM service
    modes: tuple = NONE
    info: str = "earbuds"       # device info layout
    audio: str = "five"         # audio mode layout: five, q30, a30i
    offsets: tuple = (4, 6)     # where the firmware version may start
    scale: tuple = (0, 20)      # level = (raw + first) * second
    case: bool = True
    trailer: bytes = b""
    session: bool = True        # wants the extended info and session init requests
    levels: tuple = LEVELS


MODELS = {      # keys: regex for the name after "soundcore "
    "A1": Model("A3927"),
    "A2 NC": Model("A3935", ANC),
    "A30i": Model("A3958", ("anc", "adaptive", "off", "transparency"), audio="a30i", offsets=(6,),
                  scale=(1, 10), case=False, levels=(0x00, 0x15, 0x25, 0x35, 0x45, 0x51)),
    "A3i": Model("A3992", ANC),
    "AeroFit 2": Model("A3874", scale=(1, 10), session=False),
    "K20i": Model("A3994"),
    "Liberty 3 Pro": Model("A3952", AMBIENT, trailer=b"\x01", session=False),
    "Liberty 4 NC": Model("A3947", AMBIENT, trailer=b"\x01\x00", session=False),
    "Life Tune": Model("A3029", AMBIENT),
    "Life Tune XR": Model("A3029", AMBIENT),
    "P20i": Model("A3949"),
    "P2": Model("A3919"),
    "P2i": Model("A3991"),
    "P2 Mini": Model("A3944", ANC),
    "P30i": Model("A3959", ANC),
    "P31i": Model("D1202", ANC),
    "P3": Model("A3939", ANC),
    "P3i": Model("A3993", ANC),
    "P40i": Model("A3955", ANC),
    "P41i": Model("A3937", ANC),
    "P42i": Model("D1205", ANC),
    "Q30": Model("A3028", AMBIENT, info="q30", audio="q30", session=False),
    "R50i NC": Model("A3959", AMBIENT, info="sport", offsets=(6,)),
    "Space One": Model("A3035", AMBIENT, info="single", session=False),
    "Sport X20": Model("A3968", AMBIENT, info="sport", offsets=(6,)),
    "V20i": Model("A3876", offsets=(4,), scale=(1, 10), case=False),
}
UNKNOWN = Model("", session=False)


def service(code):
    return "0cf12d31-fac3-4553-bd80-d6832e7%05x" % (int(code, 16) | 0x10000)


def encode(command, payload=b""):
    body = HOST + command.to_bytes(2, "little") + (10 + len(payload)).to_bytes(2, "little") + bytes(payload)
    return body + bytes([sum(body) & 0xFF])


class Soundcore(Driver):
    id = "soundcore"
    names = r"^soundcore +(%s)$" % "|".join(MODELS)
    uuids = tuple(dict.fromkeys(service(m.code) for m in MODELS.values())) + (SPP,)

    def __init__(self, *args):
        super().__init__(*args)
        found = [m for key, m in MODELS.items() if re.fullmatch(r"soundcore +" + key, self.name, re.I)]
        self.model = found[0] if found else UNKNOWN
        self.known = bool(found)
        self.buffer = bytearray()
        self.pending = None
        self.charging = {"left": False, "right": False}
        # Defaults are Gadgetbridge's, used until the device reports its own.
        self.strength = self.model.levels[1]
        self.vocal, self.adaptive, self.wind = 0, 1, 0
        self.anc_type = 0       # transport/outdoor/indoor
        self.anc_sub = 0        # A30i: 2 while its "ambient sound" ANC flavour is chosen

    def start(self):
        if self.model.modes:
            self.report(modes=list(self.model.modes))
        self.poll()
        if self.model.session:
            self.after(0.3, lambda: self.send(encode(CMD_EXTENDED_INFO)))
            self.after(0.6, lambda: self.send(encode(CMD_SESSION_INIT)))

    def poll(self):
        self.send(encode(CMD_DEVICE_INFO))

    def feed(self, data):
        buf = self.buffer
        buf += data
        while True:
            start = buf.find(DEVICE[:2])
            if start < 0:
                del buf[:-1]
                return
            del buf[:start]
            if len(buf) < 9:
                return
            size = int.from_bytes(buf[7:9], "little")
            if not (buf.startswith(DEVICE) and 10 <= size <= 1024):
                del buf[:2]
                continue
            if len(buf) < size:
                return
            command, payload = int.from_bytes(buf[5:7], "little"), bytes(buf[9:size - 1])
            del buf[:size]
            self._handle(command, payload)

    def _handle(self, command, payload):
        if command == CMD_DEVICE_INFO:
            self._device_info(payload)
        elif command == CMD_BATTERY and self.model.info not in ("q30", "single") and len(payload) >= 2:
            parts = {"left": self._level("left", payload[0]), "right": self._level("right", payload[1])}
            if self.model.case and len(payload) >= 3:
                parts["case"] = self._level("case", payload[2])
            self.report_battery(**parts)
        elif command == CMD_CHARGING and self.model.info not in ("q30", "single") and len(payload) >= 2:
            for part, flag in zip(("left", "right"), payload):
                if flag in (0, 1):
                    self.charging[part] = bool(flag)
                    reading = self.state["battery"][part]
                    if reading:
                        self.report_battery(**{part: {**reading, "charging": bool(flag)}})
        elif command == CMD_AUDIO_MODE:
            self._audio_mode(payload)
        elif command == CMD_SET_AUDIO_MODE and self.pending:
            self.report(mode=self.pending)
            self.pending = None

    def _level(self, part, raw):
        offset, multiplier = self.model.scale
        return level((raw + offset) * multiplier, self.charging.get(part, False))

    def _device_info(self, payload):
        model = self.model
        if model.info == "q30":
            if len(payload) >= 60:
                self.report_battery(single=self._level("single", payload[0]))
                self._audio_mode(payload[35:39])
            return
        if model.info == "single":
            if len(payload) >= 23:
                self.report_battery(single=self._level("single", payload[0]))
            return
        if model.audio == "a30i":
            if len(payload) < 78:
                return
            self._a30i_mode(payload)
        elif len(model.offsets) > 1:
            # Two layouts exist; the right one has two "01.23" versions at its offset.
            if not any(re.fullmatch(rb"(\d\d\.\d\d){2}", payload[at:at + 10]) and len(payload) >= at + 26
                       for at in model.offsets):
                return
        elif len(payload) < model.offsets[0] + 26:
            return
        self.report_battery(left=self._level("left", payload[2]), right=self._level("right", payload[3]))
        if model.info == "sport" and len(payload) >= 132:
            self._audio_mode(payload[117:123])

    def _a30i_mode(self, payload):
        selection, sub = payload[64], payload[67]
        mode = {0: {0: "anc", 1: "adaptive", 2: "anc"}.get(sub), 1: "transparency", 2: "off"}.get(selection)
        if selection == 0 and sub in (0, 2):
            self.anc_sub = sub
        self._keep_strength(payload[65])
        self.wind = int(payload[68] == 1)
        self.anc_type = payload[70] if payload[70] <= 2 else 0
        if mode:
            self.report(mode=mode)

    def _keep_strength(self, raw):
        levels = self.model.levels
        self.strength = next((v for v in levels[1:] if v & 0xF0 == raw & 0xF0), levels[1])

    def _audio_mode(self, payload):
        if self.model.audio == "a30i" or (self.known and not self.model.modes):
            return
        if self.model.audio == "q30":
            if len(payload) < 2:
                return
            self.anc_type = payload[1] if payload[1] <= 2 else 0
        else:
            if len(payload) < 5:
                return
            self._keep_strength(payload[1])
            self.vocal, self.adaptive, self.wind = (int(b == 1) for b in payload[2:5])
        mode = NAMES.get(payload[0])
        if mode:
            modes = set(self.state["modes"] or AMBIENT) | {mode}
            self.report(modes=sorted(modes, key=("anc", "adaptive", "off", "transparency").index), mode=mode)

    def set_mode(self, mode):
        code = CODES[mode]
        if self.model.audio == "q30":
            payload = [code, self.anc_type, 1]
        elif self.model.audio == "a30i":
            sub = 1 if mode == "adaptive" else self.anc_sub if mode == "anc" else 0
            payload = [code, self.strength, code, sub, self.wind, 0, self.anc_type]
        else:
            payload = [code, self.strength, self.vocal, self.adaptive, self.wind, *self.model.trailer]
        self.pending = mode     # shown once acknowledged: some models never push the mode
        self.send(encode(CMD_SET_AUDIO_MODE, bytes(payload)))
