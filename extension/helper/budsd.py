#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Talks to one pair of headphones for as long as they are connected.

    budsd.py MAC [NAME [UUID,UUID...]]     JSON states on stdout, JSON commands on stdin
    ... --status    print one state and exit
    ... --basic     no protocol, only record the level BlueZ reports

Commands: {"mode": "anc"}, {"level": 80} (BlueZ's own reading, used when no
driver fits) and, for drivers with touch settings,
{"gesture": ["double", "left", 1]}, {"cycle": ["left", 7]}

The process never reconnects by itself: opening a channel would page the
headphones and pull them back from another device. It exits, the caller decides.
"""
import errno
import json
import os
import pathlib
import selectors
import socket
import sys
import tempfile
import time

import sdp
from drivers import candidates
from drivers.base import SPP, Driver, level

READY_TIMEOUT = 8
CASE_POLL = 20          # while an earbud sits in the case
HISTORY_LIMIT = 500
STATE_DIR = pathlib.Path(os.environ.get("XDG_STATE_HOME") or pathlib.Path.home() / ".local/state") / "redmi-buds"


class Basic(Driver):
    """No open protocol: just the single level BlueZ knows."""
    id = "basic"
    poll_seconds = 0
    has_battery = False

    @property
    def ready(self):
        return self.state["battery"]["single"] is not None


def write_atomic(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent)
    with os.fdopen(fd, "w") as f:
        f.write(text)
    os.replace(tmp, path)


class Store:
    """Last known levels per device with their time, plus a short history."""

    def __init__(self, mac, name, directory=STATE_DIR):
        self.mac, self.name = mac, name
        self.last_file = directory / "last.json"
        self.history_file = directory / "history.jsonl"
        try:
            self.last = json.loads(self.last_file.read_text())
        except (OSError, ValueError):
            self.last = {}
        if not isinstance(self.last, dict):
            self.last = {}
        if any(part in self.last for part in ("left", "right", "case")):
            # Version 1 knew a single pair of Redmi Buds.
            self.last = {mac: self.last} if "redmi buds" in name.lower() else {}
        self._recorded = None

    def update(self, battery):
        now = int(time.time())
        entry = self.last.setdefault(self.mac, {})
        for part, value in battery.items():
            if value:
                entry[part] = {**value, "time": now}
        write_atomic(self.last_file, json.dumps(self.last))

        levels = {part: value["level"] for part, value in battery.items() if value}
        if levels == self._recorded or not levels:
            return
        self._recorded = levels
        try:
            lines = self.history_file.read_text().splitlines()
        except OSError:
            lines = []
        lines.append(json.dumps({"time": now, "name": self.name, **levels}, ensure_ascii=False))
        write_atomic(self.history_file, "\n".join(lines[-HISTORY_LIMIT:]) + "\n")


def log(*parts):
    print("budsd:", *parts, file=sys.stderr, flush=True)


class Channels:
    """RFCOMM channels that worked before. Some headphones refuse most service
    queries, and skipping the query also makes every later start faster."""

    def __init__(self, mac, directory=STATE_DIR):
        self.mac, self.file = mac, directory / "channels.json"
        try:
            self.known = json.loads(self.file.read_text())
        except (OSError, ValueError):
            self.known = {}

    def options(self, driver, service, name=""):
        """Yield candidate channels, the service query last."""
        tried = []
        for channel in (self.known.get(self.mac, {}).get(service), *driver.channel_hints(name, service)):
            if channel and channel not in tried:
                tried.append(channel)
                yield channel
        channel = sdp.find_channel(self.mac, service)
        if channel and channel not in tried:
            yield channel

    def remember(self, service, channel):
        if self.known.get(self.mac, {}).get(service) != channel:
            self.known.setdefault(self.mac, {})[service] = channel
            write_atomic(self.file, json.dumps(self.known))


def connect(mac, kind, protocol, port):
    for attempt in (1, 2):
        s = socket.socket(socket.AF_BLUETOOTH, kind, protocol)
        s.settimeout(8)
        try:
            s.connect((mac, port))
            return s
        except OSError as error:
            s.close()
            # A channel that was closed a moment ago stays busy for about a second.
            if error.errno != errno.EBUSY or attempt == 2:
                raise
            time.sleep(1.2)


def attempts(mac, name, uuids, driver, channels):
    """Yield (open socket, what to call once it proved to be the right one)."""
    if driver.psm:
        yield connect(mac, socket.SOCK_SEQPACKET, socket.BTPROTO_L2CAP, driver.psm), lambda: None
        return
    # Services BlueZ already knows about first. The generic serial port keeps its place.
    for service in sorted(driver.uuids, key=lambda u: u == SPP or u not in uuids):
        for channel in channels.options(driver, service, name):
            try:
                sock = connect(mac, socket.SOCK_STREAM, socket.BTPROTO_RFCOMM, channel)
            except ConnectionRefusedError:
                continue        # another model, another channel
            yield sock, lambda: channels.remember(service, channel)


class Session:
    """Runs one driver over one link, or without a link for Basic."""

    def __init__(self, driver_class, sock, mac, name, once=False, on_ready=None):
        self.sock, self.once = sock, once
        self.timers = []
        self.reported = False
        self.on_ready = on_ready
        self.commands = b""
        self.store = Store(mac, name)
        self.driver = driver_class(sock.sendall if sock else (lambda data: None), self.after, name)

    def after(self, seconds, action):
        self.timers.append((time.monotonic() + seconds, action))

    def _report(self):
        driver = self.driver
        if not (driver.changed and driver.ready):
            return
        driver.changed = False
        if self.on_ready and not self.reported:
            self.on_ready()
        self.reported = True
        self.store.update(driver.state["battery"])
        print(json.dumps({**driver.state, "touch": driver.touch}), flush=True)

    def _poll(self):
        self.driver.poll()
        in_case = self.driver.state["battery"]["case"] is not None
        self.after(min(CASE_POLL, self.driver.poll_seconds) if in_case else self.driver.poll_seconds, self._poll)

    def _command(self, line):
        driver = self.driver
        try:
            cmd = json.loads(line)
            if cmd.get("mode") in driver.state["modes"]:
                driver.set_mode(cmd["mode"])
            if "level" in cmd and not driver.has_battery:
                driver.report_battery(single=level(int(cmd["level"])))
            if driver.touch and "gesture" in cmd:
                driver.set_gesture(*cmd["gesture"])
            if driver.touch and "cycle" in cmd:
                driver.set_cycle(*cmd["cycle"])
        except (ValueError, KeyError, TypeError, AttributeError) as error:
            log(f"ignored command {line!r}: {error!r}")

    def run(self):
        """True: ended normally. False: this driver got no battery reading."""
        selector = selectors.DefaultSelector()
        if self.sock:
            self.sock.settimeout(5)
            selector.register(self.sock, selectors.EVENT_READ)
        if not self.once:
            selector.register(sys.stdin.fileno(), selectors.EVENT_READ)
        deadline = time.monotonic() + READY_TIMEOUT if self.sock else float("inf")
        self.driver.start()
        if self.driver.poll_seconds:
            self.after(self.driver.poll_seconds, self._poll)

        while True:
            now = time.monotonic()
            if not self.reported and now > deadline:
                return False
            due = [t for t in self.timers if t[0] <= now]
            self.timers = [t for t in self.timers if t[0] > now]
            for _, action in due:
                action()
            wakes = [t[0] for t in self.timers] + ([] if self.reported else [deadline])
            wait = min(wakes) - time.monotonic() if wakes else float("inf")
            for key, _ in selector.select(None if wait == float("inf") else max(0, wait) + 0.005):
                if key.fileobj is self.sock:
                    data = self.sock.recv(4096)
                    if not data:
                        return self.reported
                    try:
                        self.driver.feed(data)
                    except (IndexError, KeyError, ValueError) as error:
                        log(f"ignored message {data.hex()}: {error!r}")
                else:
                    data = os.read(key.fd, 4096)
                    if not data:
                        return True     # the extension is gone
                    *lines, self.commands = (self.commands + data).split(b"\n")
                    for line in lines:
                        self._command(line)
            self._report()
            if self.once and self.reported:
                self.once = False
                self.after(1, lambda: sys.exit(0))


def main(args):
    flags = {"--status", "--basic"}.intersection(args)
    values = [a for a in args if a not in flags]
    if len(values) == 1:        # version 1 of the extension, still loaded until the next login
        values.append("Redmi Buds")
    mac, name, uuids = (values + [""])[:3]
    once = "--status" in flags
    uuids = uuids.lower().split(",")
    channels = Channels(mac)
    failure = None
    for driver in [] if "--basic" in flags else candidates(name, uuids):
        try:
            for sock, on_ready in attempts(mac, name, uuids, driver, channels):
                session = Session(driver, sock, mac, name, once, on_ready)
                with sock:
                    try:
                        if session.run():
                            return
                    except ConnectionError as error:
                        if session.reported:
                            raise
                        log(f"{driver.id}: {error}")    # not its protocol: hung up on us
                        continue
                log(f"{driver.id}: no answer")
        except OSError as error:
            if error.errno in (errno.EHOSTDOWN, errno.EHOSTUNREACH, errno.ENOTCONN, errno.ECONNRESET):
                raise           # the headphones left
            log(f"{driver.id}: {error}")
            failure = error
    if failure:
        raise failure           # may well work in a moment, so let the caller retry
    if once:
        sys.exit("budsd: only the level reported by BlueZ is available")
    Session(Basic, None, mac, name).run()


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except OSError as error:
        sys.exit(f"budsd: {error}")
    except KeyboardInterrupt:
        pass
