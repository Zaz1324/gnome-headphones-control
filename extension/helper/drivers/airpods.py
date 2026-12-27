# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025 LibrePods contributors
"""AirPods (and relatives speaking Apple's AAP): battery and noise modes.

Ported from LibrePods (kavishdevar/librepods, GPL-3.0-or-later):
linux/airpods_packets.h, battery.hpp, main.cpp; model capabilities from
android/.../data/AirPods.kt.
"""
from .base import Driver, level

SERVICE = "74ec2172-0bad-4d01-8f77-997b2be0722a"

HANDSHAKE = bytes.fromhex("00000400010002000000000000000000")
SET_FEATURES = bytes.fromhex("040004004d00d700000000000000")
REQUEST_NOTIFICATIONS = bytes.fromhex("040004000f00ffffffffff")
HANDSHAKE_ACK = bytes.fromhex("01000400")
FEATURES_ACK = bytes.fromhex("040004002b00")
BATTERY = bytes.fromhex("040004000400")
METADATA = bytes.fromhex("040004001d")
NOISE = bytes.fromhex("0400040009000d")

MODES = {1: "off", 2: "anc", 3: "transparency", 4: "adaptive"}
MODE_CODES = {name: code for code, name in MODES.items()}
PARTS = {0x01: "single", 0x02: "right", 0x04: "left", 0x08: "case"}
CHARGING, DISCONNECTED = 0x01, 0x04

BASIC = ["anc", "off", "transparency"]
WITH_ADAPTIVE = ["anc", "adaptive", "off", "transparency"]
# By the model number in the metadata packet; anything else is judged by what it reports.
MODELS = {
    **dict.fromkeys("A1523 A1722 A2032 A2031 A2565 A2564 A3053 A3050 A3054".split(), []),
    **dict.fromkeys("A2084 A2083".split(), BASIC),
    **dict.fromkeys(("A3056 A3055 A3057 A3531 A3532 A3533 A3439 A3440 A3441 A2931 A2699 A2698 "
                     "A3047 A3048 A3049 A3063 A3064 A3065").split(), WITH_ADAPTIVE),
}


class AirPods(Driver):
    id = "airpods"
    names = r"airpods"
    psm = 0x1001
    poll_seconds = 0        # everything is pushed

    def __init__(self, *args):
        super().__init__(*args)
        self.model_modes = None     # unknown until the metadata names a listed model
        self.reported_mode = None

    @classmethod
    def matches(cls, name, uuids):
        return super().matches(name, uuids) or SERVICE in uuids     # renamed AirPods, Beats

    def start(self):
        self.send(HANDSHAKE)
        # Only some models acknowledge the features packet; ask anyway if nothing came.
        self.after(2, self._ask_again)

    def _ask_again(self):
        if not self.ready:
            self.send(REQUEST_NOTIFICATIONS)

    def feed(self, data):
        # L2CAP keeps boundaries: one call, one packet.
        if data.startswith(HANDSHAKE_ACK):
            self.send(SET_FEATURES)
        elif data.startswith(FEATURES_ACK):
            self.send(REQUEST_NOTIFICATIONS)
        elif data.startswith(BATTERY):
            self._battery(data)
        elif len(data) == 11 and data.startswith(NOISE):
            if data[7] in MODES:
                self.reported_mode = MODES[data[7]]
                self._noise()
        elif data.startswith(METADATA):
            # six unknown bytes, then name, model number, manufacturer (NUL-terminated)
            strings = data[11:].split(b"\0")
            if len(strings) > 2:
                self.model_modes = MODELS.get(strings[1].decode("ascii", "replace"))
                self._noise()

    def _battery(self, data):
        if len(data) < 7 or data[6] > 3 or len(data) != 7 + 5 * data[6]:
            return
        parts = {}
        for i in range(7, len(data), 5):
            kind, spacer, value, status, end = data[i:i + 5]
            if spacer != 1 or end != 1:
                return
            if kind in PARTS:
                parts[PARTS[kind]] = None if status == DISCONNECTED else level(value, status == CHARGING)
        self.report_battery(**parts)

    def _noise(self):
        modes = self.model_modes
        if modes is None:
            if self.reported_mode is None:
                return
            modes = WITH_ADAPTIVE if self.reported_mode == "adaptive" or "adaptive" in self.state["modes"] else BASIC
        self.report(modes=list(modes), mode=self.reported_mode if self.reported_mode in modes else None)

    def set_mode(self, mode):
        self.send(NOISE + bytes([MODE_CODES[mode], 0, 0, 0]))
