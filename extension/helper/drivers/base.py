# SPDX-License-Identifier: AGPL-3.0-or-later
"""What every headphone driver looks like.

A driver never touches sockets or clocks: it gets bytes through feed(), sends
through self.send() and asks for delays through self.after(). That keeps each
one testable with recorded bytes.
"""
import re

SPP = "00001101-0000-1000-8000-00805f9b34fb"
MODES = ("anc", "adaptive", "off", "transparency")


def level(value, charging=False):
    """A battery reading, or None for values no battery can have."""
    return {"level": value, "charging": bool(charging)} if 0 <= value <= 100 else None


class Driver:
    id = ""
    names = None            # regex on the Bluetooth name
    uuids = ()              # RFCOMM services to try, in order
    psm = None              # set for L2CAP devices instead of uuids
    poll_seconds = 300      # 0: never poll
    has_battery = True      # False: BlueZ's own reading is used instead
    touch = False           # offers per-earbud touch settings

    def __init__(self, send, after, name=""):
        self.send = send            # send(bytes)
        self.after = after          # after(seconds, callable)
        self.name = name
        self.changed = False
        self.state = {"driver": self.id, "modes": [], "mode": None,
                      "battery": {"left": None, "right": None, "case": None, "single": None}}

    @classmethod
    def matches(cls, name, uuids):
        """By name, or by a service UUID that only this family advertises."""
        if cls.names and re.search(cls.names, name, re.I):
            return True
        return any(u in uuids for u in cls.uuids if u != SPP)

    @classmethod
    def channel_hints(cls, name, service):
        """RFCOMM channels known from real devices, tried before asking the device."""
        return ()

    # -- to implement ---------------------------------------------------------
    def start(self):
        """Begin the handshake and ask for battery and mode."""

    def feed(self, data):
        """Handle received bytes; frames may arrive split or glued together."""

    def poll(self):
        """Ask for the battery again."""

    def set_mode(self, mode):
        """Switch to one of self.state["modes"]."""

    # -- helpers --------------------------------------------------------------
    @property
    def ready(self):
        """The headphones answered, so this is the right driver."""
        return any(self.state["battery"].values()) if self.has_battery else self.state["mode"] is not None

    def report(self, **values):
        """Update state keys (mode=..., modes=[...], ...)."""
        for key, value in values.items():
            if self.state.get(key) != value:
                self.state[key] = value
                self.changed = True

    def report_battery(self, **parts):
        """report_battery(left=level(80), case=None): parts not named keep their value."""
        self.report(battery={**self.state["battery"], **parts})
