"""Shared by the driver tests: a driver wired to lists instead of Bluetooth."""
import pathlib
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "extension/helper"))


class Link:
    def __init__(self, driver_class, name=""):
        self.sent = []          # bytes the driver wrote
        self.timers = []        # (seconds, action) it asked for
        self.driver = driver_class(self.sent.append, lambda s, a: self.timers.append((s, a)), name)
