#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Talks to one pair of Redmi Buds for as long as they are connected.

    budsd.py MAC             JSON states on stdout, JSON commands on stdin
    budsd.py MAC --status    print one state and exit

Commands: {"mode": "anc"}, {"gesture": ["double", "left", 1]},
          {"cycle": ["left", 7]}

The process never reconnects by itself: opening the channel would page the
buds and pull them back from another device. It exits, the caller decides.
"""
import json
import os
import pathlib
import selectors
import socket
import sys
import tempfile
import time
import uuid

import protocol as p

DEFAULT_CHANNEL = 29
CONTROL_UUID = uuid.UUID("0000fd2d-0000-1000-8000-00805f9b34fb")
HANDSHAKE_TIMEOUT = 8
CASE_POLL = 20          # the buds announce changes; this only catches what they miss
WORN_POLL = 300
HISTORY_LIMIT = 500
REREAD_DELAY = 0.5      # settings are committed a moment after they are acknowledged
STATE_DIR = pathlib.Path(os.environ.get("XDG_STATE_HOME") or pathlib.Path.home() / ".local/state") / "redmi-buds"


def find_channel(mac):
    """Ask the buds which RFCOMM channel carries the control service (SDP)."""
    with socket.socket(socket.AF_BLUETOOTH, socket.SOCK_SEQPACKET, socket.BTPROTO_L2CAP) as s:
        s.settimeout(6)
        s.connect((mac, 1))
        query = b"\x35\x11\x1c" + CONTROL_UUID.bytes + b"\x02\x00" + b"\x35\x03\x09\x00\x04" + b"\x00"
        s.send(b"\x06\x00\x01" + len(query).to_bytes(2, "big") + query)
        reply = s.recv(1024)
    at = reply.find(b"\x19\x00\x03\x08")  # UUID16 RFCOMM, uint8 channel
    return reply[at + 4] if 0 <= at < len(reply) - 4 else None


def open_channel(mac):
    def attempt(channel):
        s = socket.socket(socket.AF_BLUETOOTH, socket.SOCK_STREAM, socket.BTPROTO_RFCOMM)
        s.settimeout(8)
        try:
            s.connect((mac, channel))
            return s
        except OSError:
            s.close()
            raise

    try:
        return attempt(DEFAULT_CHANNEL)
    except OSError:
        channel = find_channel(mac)
        if channel is None:
            raise
        time.sleep(0.5)
        return attempt(channel)


class Store:
    """Last known levels with their time, plus a short history."""

    def __init__(self, directory=STATE_DIR):
        self.last_file = directory / "last.json"
        self.history_file = directory / "history.jsonl"
        directory.mkdir(parents=True, exist_ok=True)
        try:
            self.last = json.loads(self.last_file.read_text())
            assert isinstance(self.last, dict)
        except (OSError, ValueError, AssertionError):
            self.last = {}
        self._recorded = None

    def _write(self, path, text):
        fd, tmp = tempfile.mkstemp(dir=path.parent)
        with os.fdopen(fd, "w") as f:
            f.write(text)
        os.replace(tmp, path)

    def update(self, battery):
        now = int(time.time())
        for part, value in battery.items():
            if value:
                self.last[part] = {**value, "time": now}
        self._write(self.last_file, json.dumps(self.last))

        levels = {part: value and value["level"] for part, value in battery.items()}
        if levels == self._recorded or not any(battery.values()):
            return
        self._recorded = levels
        try:
            lines = self.history_file.read_text().splitlines()
        except OSError:
            lines = []
        lines.append(json.dumps({"time": now, **levels}))
        self._write(self.history_file, "\n".join(lines[-HISTORY_LIMIT:]) + "\n")


class Buds:
    def __init__(self, send, store):
        self._send_raw = send
        self.store = store
        self.seq = 0
        self.ready = False
        self.reread_at = None
        self.challenge = os.urandom(16)
        self.state = {"ready": False, "mode": None, "gestures": {}, "cycle": None,
                      "battery": {"left": None, "right": None, "case": None}}

    def request(self, opcode, payload):
        self._send_raw(p.encode(p.REQUEST, opcode, self.seq, payload))
        self.seq = (self.seq + 1) & 0xFF

    def reply(self, opcode, seq, payload=b""):
        self._send_raw(p.encode(p.RESPONSE, opcode, seq, payload))

    def start(self):
        self.request(p.OP_AUTH_CHALLENGE, b"\x01" + self.challenge)

    def poll(self):
        self.request(p.OP_DEVICE_INFO, b"\xff" * 4)

    def read_touch_settings(self):
        self.reread_at = None
        for config in (p.CFG_GESTURES, p.CFG_NOISE_CYCLE):
            self.request(p.OP_GET_CONFIG, config.to_bytes(2, "big"))

    def handle(self, message):
        """Process one message; returns True when the state should be reported."""
        kind, opcode, seq, data = message
        before = json.dumps(self.state)
        incoming_request = kind & 0x40

        if opcode == p.OP_AUTH_CHALLENGE:
            if len(data) < 17:
                raise ConnectionError("handshake refused")
            if incoming_request:
                self.reply(opcode, seq, b"\x01" + p.challenge_response(data[1:17]))
            elif data[1:17] == p.challenge_response(self.challenge):
                self.request(p.OP_AUTH_CONFIRM, b"\x01\x00")
            else:
                raise ConnectionError("unexpected handshake answer")
            return False
        if opcode == p.OP_AUTH_CONFIRM:
            if incoming_request:
                self.reply(opcode, seq, b"\x01")
                self.ready = True
                self.poll()
                self.request(p.OP_RUN_INFO, b"\xff" * 4)
                self.read_touch_settings()
            return False

        if incoming_request:
            self.reply(opcode, seq)
        if opcode == p.OP_DEVICE_INFO:
            for kind_, value in p.tlvs(data):
                if kind_ == 0x07:
                    self._battery(value)
        elif opcode == p.OP_RUN_INFO:
            for kind_, value in p.tlvs(data):
                if kind_ == 0x09 and value:
                    self._mode(value[0])
        elif opcode == p.OP_REPORT_STATUS:
            for kind_, value in p.tlvs(data):
                if kind_ == 0x00:
                    self._battery(value)
                elif kind_ == 0x04 and value:
                    self._mode(value[0])
        elif opcode in (p.OP_GET_CONFIG, p.OP_NOTIFY_CONFIG):
            for config, value in p.configs(data):
                if config == p.CFG_GESTURES:
                    self.state["gestures"].update(p.gestures(value))
                elif config == p.CFG_NOISE_CYCLE and len(value) >= 2:
                    self.state["cycle"] = [value[0], value[1]]
                elif config == p.CFG_NOISE and value:
                    self._mode(value[0])
        # A re-read is always reported, so a refused setting snaps back in the UI.
        return opcode == p.OP_GET_CONFIG or json.dumps(self.state) != before

    def _mode(self, code):
        self.state["mode"] = p.MODES.get(code, self.state["mode"])

    def _battery(self, data):
        if len(data) < 3:
            return
        self.state["battery"] = p.batteries(data)
        self.state["ready"] = True
        self.store.update(self.state["battery"])

    def command(self, cmd):
        if not self.ready:
            return
        if "mode" in cmd:
            self.request(p.OP_VENDOR_SET, bytes([2, 4, p.MODE_CODES[cmd["mode"]]]))
        if "gesture" in cmd:
            tap, side, action = cmd["gesture"]
            self._set_sides(p.CFG_GESTURES, [p.TAP_CODES[tap]], side, action)
        if "cycle" in cmd:
            side, mask = cmd["cycle"]
            self._set_sides(p.CFG_NOISE_CYCLE, [], side, mask)

    def _set_sides(self, config, prefix, side, value):
        # 0xFF leaves the other earbud as it is.
        pair = {"left": [value, 0xFF], "right": [0xFF, value]}[side]
        self.request(p.OP_SET_CONFIG, p.config_payload(config, prefix + pair))
        self.reread_at = time.monotonic() + REREAD_DELAY  # touch changes are not announced


def emit(state):
    print(json.dumps(state), flush=True)


def run(mac, once=False):
    sock = open_channel(mac)
    sock.settimeout(5)
    store = Store()
    buds = Buds(sock.sendall, store)
    frames = p.FrameBuffer()
    commands = b""
    selector = selectors.DefaultSelector()
    selector.register(sock, selectors.EVENT_READ)
    if not once:
        selector.register(sys.stdin.fileno(), selectors.EVENT_READ)
    buds.start()
    deadline = time.monotonic() + HANDSHAKE_TIMEOUT
    next_poll = None

    while True:
        now = time.monotonic()
        if not buds.state["ready"] and now > deadline:
            raise TimeoutError("the buds did not finish the handshake")
        if buds.ready:
            in_case = buds.state["battery"]["case"] is not None
            if next_poll is not None and now >= next_poll:
                buds.poll()
                next_poll = None
            if next_poll is None:
                next_poll = now + (CASE_POLL if in_case else WORN_POLL)
        if buds.reread_at and now >= buds.reread_at:
            buds.read_touch_settings()
        wake = next_poll if next_poll and buds.state["ready"] else deadline
        wake = min(wake, buds.reread_at or wake)
        for key, _ in selector.select(max(0, wake - now) + 0.01):
            if key.fileobj is sock:
                data = sock.recv(4096)
                if not data:
                    return
                for message in frames.feed(data):
                    if buds.handle(message) and buds.state["ready"] and not once:
                        emit(buds.state)
            else:
                data = os.read(key.fd, 4096)
                if not data:
                    return  # the extension is gone
                *lines, commands = (commands + data).split(b"\n")
                for line in lines:
                    try:
                        buds.command(json.loads(line))
                    except (ValueError, KeyError, TypeError) as error:
                        print(f"ignored command {line!r}: {error!r}", file=sys.stderr)
        if once and buds.state["ready"] and buds.state["mode"] and buds.state["cycle"]:
            emit(buds.state)
            return


if __name__ == "__main__":
    try:
        run(sys.argv[1], once="--status" in sys.argv[2:])
    except OSError as error:
        sys.exit(f"budsd: {error}")
    except KeyboardInterrupt:
        pass
