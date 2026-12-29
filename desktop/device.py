# SPDX-License-Identifier: AGPL-3.0-or-later
"""Follows paired headphones in BlueZ and runs the helper while one is connected.

The same job as extension/device.js, for every desktop other than GNOME.
"""
import json
import os
import pathlib
import sys
import time

from gi.repository import Gio, GLib

DEVICE, BATTERY, TRANSPORT = "org.bluez.Device1", "org.bluez.Battery1", "org.bluez.MediaTransport1"
ICONS = ("audio-headset", "audio-headphones")
CONNECT_ATTEMPTS = 3
CONNECT_TIMEOUT_MS = 45000
RETRY_PAUSE_MS = 2000                   # BlueZ drops a failed link about this much later
AUDIO_WAIT_SECONDS = 30                 # some headsets never open a music channel
RESTART_SECONDS = (4, 10, 30, 60)       # then settle for BlueZ's own battery level
STATE_DIR = pathlib.Path(os.environ.get("XDG_STATE_HOME") or pathlib.Path.home() / ".local/state") / "redmi-buds"
PARTS = ("left", "right", "case", "single")


def helper_path():
    here = pathlib.Path(__file__).resolve().parent
    for folder in (here / "helper", here.parent / "extension/helper"):      # installed, or in the repository
        if (folder / "budsd.py").exists():
            return folder / "budsd.py"
    sys.exit("headphonectl: the helper is missing, please install again")


def value(proxy, name):
    found = proxy.get_cached_property(name) if proxy else None
    return found.unpack() if found is not None else None


def bluez():
    return Gio.DBusObjectManagerClient.new_for_bus_sync(
        Gio.BusType.SYSTEM, Gio.DBusObjectManagerClientFlags.DO_NOT_AUTO_START, "org.bluez", "/", None, None, None)


def paired(manager):
    """Device proxies of all paired headphones."""
    proxies = [o.get_interface(DEVICE) for o in manager.get_objects()]
    return [p for p in proxies if value(p, "Paired") and value(p, "Icon") in ICONS]


def bluez_level(manager, proxy):
    return value(manager.get_interface(proxy.get_object_path(), BATTERY), "Percentage")


def has_audio(manager, proxy):
    """Connected only means linked; without this channel there is no sound."""
    inside = proxy.get_object_path() + "/"
    return any(o.get_object_path().startswith(inside) and o.get_interface(TRANSPORT) for o in manager.get_objects())


def load_last():
    """Levels last seen, by address and part."""
    try:
        last = json.loads((STATE_DIR / "last.json").read_text())
    except (OSError, ValueError):
        return {}
    return last if isinstance(last, dict) else {}


def by_last_use(proxies, last):
    """Headphones seen before, the most recent first."""
    def seen(proxy):
        parts = last.get(value(proxy, "Address"))
        return max((p.get("time", 0) for p in parts.values() if isinstance(p, dict)), default=0) \
            if isinstance(parts, dict) else 0
    return sorted((p for p in proxies if seen(p)), key=seen, reverse=True)


def basic_state(level):
    return {"driver": "bluez", "modes": [], "mode": None, "touch": False,
            "battery": {"left": None, "right": None, "case": None, "single": {"level": level, "charging": False}}}


class Headphones:
    """Calls on_change() after every update."""

    def __init__(self, on_change):
        self.on_change = on_change
        self.state = None
        self.connecting = self.failed = False
        self.proxy, self.address = None, None
        self._helper, self._restarts, self._restart_id, self._forwarded = None, 0, 0, None
        self._audio_wait_id = self._retry_id = 0
        self._attempt = None            # replaced by every new attempt, so an old answer can be told apart
        self._connected_now = set()
        self.last = load_last()
        self.manager = bluez()
        for signal in ("object-added", "object-removed", "interface-added", "interface-removed"):
            self.manager.connect(signal, lambda *_: self._sync())
        self.manager.connect("interface-proxy-properties-changed", self._properties_changed)
        self._sync(initial=True)

    # -- what to show -----------------------------------------------------------
    @property
    def name(self):
        return value(self.proxy, "Alias") or ""

    @property
    def connected(self):
        return bool(value(self.proxy, "Connected"))

    @property
    def waiting_for_audio(self):
        """Linked, but without sound so far."""
        return bool(self._audio_wait_id)

    def others(self):
        return [p for p in paired(self.manager) if p.get_object_path() != self._path()]

    def level(self, part):
        """{"level", "charging", "live"}, the last one seen when not live, or None."""
        live = self.state and self.state["battery"].get(part)
        if live:
            return {**live, "live": True}
        seen = self.last.get(value(self.proxy, "Address"), {}).get(part)
        return {**seen, "charging": False, "live": False} if seen else None

    def snapshot(self):
        """What other programs get over D-Bus."""
        return {"name": self.name, "connected": self.connected, **(self.state or basic_state(0) | {
            "driver": None, "battery": dict.fromkeys(PARTS)})}

    # -- following BlueZ ----------------------------------------------------------
    def _path(self):
        return self.proxy.get_object_path() if self.proxy else None

    def _properties_changed(self, _manager, _object, proxy, *_):
        if proxy.get_interface_name() in (DEVICE, BATTERY):
            self._sync()

    def _pick(self, initial):
        """The headphones connected last win; without any, the ones used last."""
        found = paired(self.manager)
        connected = [p for p in found if value(p, "Connected")]
        arrived = [] if initial else [p for p in connected if p.get_object_path() not in self._connected_now]
        self._connected_now = {p.get_object_path() for p in connected}
        same = [p for p in found if p.get_object_path() == self._path()]
        seen = by_last_use(found, self.last)
        for choice in (arrived, [p for p in same if p in connected], connected, same, seen, found):
            if choice:
                return choice[0]
        return None

    def _sync(self, initial=False):
        self.proxy = self._pick(initial)
        address = value(self.proxy, "Address") if self.connected else None
        if address != self.address:
            self.address = address
            self._stop()
            self._stop_audio_wait()
            self.state, self._restarts = None, 0
            if address:
                self.failed = False
                self._audio_wait_id = GLib.timeout_add_seconds(AUDIO_WAIT_SECONDS, self._audio_wait_over)
        if self._audio_wait_id and has_audio(self.manager, self.proxy):
            self._stop_audio_wait()
            self.failed = False
            self._start()
        self._forward_level()
        self.on_change()

    # The helper's channel keeps the link up. While BlueZ is stuck on its way to
    # the audio channel, that would stop it from dropping the link and starting over.
    def _audio_wait_over(self):
        if self.connecting:
            return GLib.SOURCE_CONTINUE
        self._audio_wait_id = 0
        self._start()
        self.on_change()
        return GLib.SOURCE_REMOVE

    def _stop_audio_wait(self):
        if self._audio_wait_id:
            GLib.source_remove(self._audio_wait_id)
        self._audio_wait_id = 0

    def _forward_level(self):
        """For headphones without an open protocol, BlueZ's own reading is all there is."""
        level = bluez_level(self.manager, self.proxy) if self.address else None
        if level is None:
            return
        if self._helper and level != self._forwarded:
            self._forwarded = level
            self._write({"level": level})
        if self._restarts and (not self.state or self.state["driver"] == "bluez"):
            self._set_state(basic_state(level))

    def _set_state(self, state):
        self.state = state
        seen = self.last.setdefault(self.address, {})
        for part, reading in state["battery"].items():
            if reading:
                seen[part] = {**reading, "time": int(time.time())}
        self.on_change()

    # -- the helper ---------------------------------------------------------------
    def _start(self):
        self._restart_id = 0
        command = [sys.executable, str(helper_path()), self.address, self.name, ",".join(value(self.proxy, "UUIDs") or [])]
        if self._restarts > len(RESTART_SECONDS):
            command.append("--basic")
        self._helper = Gio.Subprocess.new(command, Gio.SubprocessFlags.STDIN_PIPE | Gio.SubprocessFlags.STDOUT_PIPE)
        self._forwarded = None
        self._forward_level()
        self._read(self._helper, Gio.DataInputStream.new(self._helper.get_stdout_pipe()))
        return GLib.SOURCE_REMOVE

    def _read(self, process, output):
        def done(stream, result):
            try:
                line = stream.read_line_finish(result)[0]
                state = json.loads(line) if line else None
            except (GLib.Error, ValueError):
                state = None
            if process is not self._helper:
                return                  # replaced or stopped meanwhile
            if state is None:
                self._dropped(process)
                return
            self._restarts = 0
            self._set_state(state)
            self._read(process, output)
        output.read_line_async(GLib.PRIORITY_DEFAULT, None, done)

    def _dropped(self, process):
        """Still connected but the channel closed: try again a little later."""
        process.force_exit()
        self._helper = None
        delay = RESTART_SECONDS[min(self._restarts, len(RESTART_SECONDS) - 1)]
        self._restarts += 1
        self._forward_level()
        self._restart_id = GLib.timeout_add_seconds(delay, self._start)

    def _stop(self):
        if self._restart_id:
            GLib.source_remove(self._restart_id)
        self._restart_id = 0
        helper, self._helper = self._helper, None
        if helper:
            helper.force_exit()

    def _write(self, command):
        if not self._helper:
            return False
        try:
            self._helper.get_stdin_pipe().write_all(json.dumps(command).encode() + b"\n", None)
            return True
        except GLib.Error:
            return False

    # -- commands -----------------------------------------------------------------
    def send(self, command):
        return self.state is not None and self._write(command)

    def next_mode(self):
        modes = [m for m in ("anc", "adaptive", "off", "transparency") if self.state and m in self.state["modes"]]
        if not modes:
            return False
        current = self.state["mode"]
        return self.send({"mode": modes[(modes.index(current) + 1) % len(modes) if current in modes else 0]})

    def disconnect(self):
        self._stop_connecting()
        if self.proxy:
            self.proxy.call("Disconnect", None, Gio.DBusCallFlags.NONE, CONNECT_TIMEOUT_MS, None, None)

    def connect(self, proxy=None, attempt=1):
        """The first attempt after boot or resume can stall inside BlueZ; the next one goes through."""
        proxy = proxy or self.proxy
        if not proxy or (self.connecting and attempt == 1):
            return
        self.connecting, self.failed = True, False
        current = self._attempt = object()

        def again():
            self._retry_id = 0
            if has_audio(self.manager, proxy):
                self.connecting = False
                self.on_change()
            else:
                self.connect(proxy, attempt + 1)
            return GLib.SOURCE_REMOVE

        def done(source, result):
            try:
                source.call_finish(result)
                good = True
            except GLib.Error:
                good = has_audio(self.manager, proxy)
            if self._attempt is not current:
                return                  # the user changed their mind
            if not good and attempt < CONNECT_ATTEMPTS:
                self._retry_id = GLib.timeout_add(RETRY_PAUSE_MS, again)
                return
            self.connecting, self.failed = False, not good
            self.on_change()
        proxy.call("Connect", None, Gio.DBusCallFlags.NONE, CONNECT_TIMEOUT_MS, None, done)
        self.on_change()

    def _stop_connecting(self):
        if self._retry_id:
            GLib.source_remove(self._retry_id)
        self._retry_id, self._attempt, self.connecting = 0, None, False

    def close(self):
        self.address = None
        self._stop_connecting()
        self._stop_audio_wait()
        self._stop()
