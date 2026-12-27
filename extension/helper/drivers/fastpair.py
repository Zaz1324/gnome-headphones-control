# SPDX-License-Identifier: AGPL-3.0-or-later
"""Google Fast Pair message stream: battery for any brand that supports it.

https://developers.google.com/nearby/fast-pair/specifications/extensions/messagestream
Noise control also exists there, but changing it needs the phone's account key.
"""
from .base import Driver, level

DEVICE_INFO, BATTERY = 0x03, 0x03


class FastPair(Driver):
    id = "fastpair"
    uuids = ("df21fe2c-2515-4fdb-8886-f12c4d67927c",)
    poll_seconds = 0        # the headphones push every change

    def __init__(self, *args):
        super().__init__(*args)
        self._buffer = b""

    def feed(self, data):
        self._buffer += data
        while len(self._buffer) >= 4:
            end = 4 + int.from_bytes(self._buffer[2:4], "big")
            if len(self._buffer) < end:
                return
            group, code, body = self._buffer[0], self._buffer[1], self._buffer[4:end]
            self._buffer = self._buffer[end:]
            if (group, code) != (DEVICE_INFO, BATTERY):
                continue
            readings = [level(b & 0x7F, b & 0x80) for b in body]    # 0x7F: unknown
            if len(readings) >= 3:
                self.report_battery(left=readings[0], right=readings[1], case=readings[2])
            elif len(readings) == 1:
                self.report_battery(single=readings[0])
