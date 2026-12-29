#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Try your headphones and turn the result into a test.

    python3 tools/record.py "Sony WH-1000XM4"

Reads the battery, switches through the noise modes, asks you whether each one
was right and writes recordings/<model>.json. From then on the tests replay that
file, so nobody can break your model without noticing.

Only messages that the result depends on are kept. Text in them (serial numbers,
names) is blanked where possible, and a file with a Bluetooth address is refused.
"""
import json
import pathlib
import re
import select
import subprocess
import sys
import time
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "extension/helper"))

import budsd
from drivers import candidates

FOLDER = ROOT / "recordings"
AUDIO = ("0000110b-", "0000111e-", "00001108-")     # speaker, hands-free, headset
KEYS = ("battery", "modes", "mode")
NAMES = {"anc": "noise cancelling", "adaptive": "adaptive", "off": "off", "transparency": "transparency"}
TEXT = re.compile(rb"[ -~]{5,}")
SETTLE = 3              # seconds for the rest of the first answers


class Problem(Exception):
    """Something to tell the user, without a traceback."""


# -- replaying ----------------------------------------------------------------
def fixed_random():
    """Redmi Buds answer a random challenge; a fixed one makes the answer repeatable."""
    return mock.patch("os.urandom", lambda n: bytes(n))


def snapshot(driver):
    return json.loads(json.dumps({key: driver.state[key] for key in KEYS}))


def replay(recording):
    """Feed a recording to its driver. Returns [(expected state, actual state), ...]."""
    name = recording.get("name", recording["model"])
    found = [d for d in candidates(name, recording["services"]) if d.id == recording["driver"]]
    if not found:
        raise LookupError(f"{name!r} no longer finds the driver {recording['driver']!r}")
    with fixed_random():
        driver = found[0](lambda data: None, lambda seconds, action: None, name)
    driver.start()
    results = []
    for step in recording["steps"]:
        if "received" in step:
            driver.feed(bytes.fromhex(step["received"]))
        elif "switch" in step:
            driver.set_mode(step["switch"])
        else:
            results.append((step["state"], snapshot(driver)))
    return results


def holds(recording):
    try:
        results = replay(recording)
    except (LookupError, ValueError, ConnectionError):
        return False
    return bool(results) and all(expected == actual for expected, actual in results)


# -- removing what is private or not needed -----------------------------------
def address_forms(address):
    raw = bytes.fromhex(address.replace(":", ""))
    forms = [raw, raw[::-1]]
    for separator in (":", "-", ""):
        for order in (raw, raw[::-1]):
            text = order.hex(separator) if separator else order.hex()
            forms += [text.encode(), text.upper().encode()]
    return forms


def clean(recording, addresses):
    """A copy with only the needed messages, and as little text as possible."""
    recording = json.loads(json.dumps(recording))
    steps = recording["steps"]
    for i in range(len(steps) - 1, -1, -1):
        if "received" in steps[i]:
            step = steps.pop(i)
            if not holds(recording):
                steps.insert(i, step)

    def replace(step, data, start, end, filler):
        before = step["received"]
        step["received"] = (data[:start] + filler * (end - start) + data[end:]).hex()
        if not holds(recording):
            step["received"] = before

    secrets = [form for address in addresses for form in address_forms(address)]
    for step in steps:
        if "received" not in step:
            continue
        for secret in secrets:
            data = bytes.fromhex(step["received"])
            at = data.find(secret)
            while at >= 0:
                replace(step, data, at, at + len(secret), b"\0")
                data = bytes.fromhex(step["received"])
                at = data.find(secret, at + 1)
        if recording["driver"] == "fastpair":       # message 03 02: the current low energy address
            data = bytes.fromhex(step["received"])
            for match in re.finditer(rb"\x03\x02\x00\x06(.{6})", data, re.S):
                replace(step, bytes.fromhex(step["received"]), *match.span(1), b"\0")
        for match in TEXT.finditer(bytes.fromhex(step["received"])):
            replace(step, bytes.fromhex(step["received"]), *match.span(), b"x")
        if any(secret in bytes.fromhex(step["received"]) for secret in secrets):
            raise Problem("A needed message contains a Bluetooth address, so no file was written.\n"
                          "Please open a headphone report and mention this message.")

    if "name" in recording:                         # the model alone is enough for most brands
        name = recording.pop("name")
        if not holds(recording):
            recording["name"] = name
    return recording


def left_text(recording):
    found = [match.group().decode() for step in recording["steps"] if "received" in step
             for match in TEXT.finditer(bytes.fromhex(step["received"])) if match.group().strip(b"x")]
    return ([recording["name"]] if "name" in recording else []) + found


def public_name(name):
    """Bluetooth names can hold the owner's name or the end of the address."""
    name = re.sub(r"^.*['’]\w*\s+", "", name)               # Sam's AirPods Pro
    return re.sub(r"\s*\([0-9A-F]{4}\)$", "", name)         # Galaxy Buds2 Pro (1A2B)


# -- the headphones -----------------------------------------------------------
class Tape:
    """A connected socket that remembers what came in."""

    def __init__(self, sock, driver_class, name):
        self.sock, self.steps, self.timers = sock, [], []
        with fixed_random():
            self.driver = driver_class(sock.sendall, self._after, name)

    def _after(self, seconds, action):
        self.timers.append((time.monotonic() + seconds, action))

    def run(self, seconds, done=lambda: False):
        end = time.monotonic() + seconds
        while not done():
            now = time.monotonic()
            if now >= end:
                return False
            due = [t for t in self.timers if t[0] <= now]
            self.timers = [t for t in self.timers if t[0] > now]
            for _, action in due:
                action()
            wake = min([end] + [t[0] for t in self.timers])
            if select.select([self.sock], [], [], max(0, wake - time.monotonic()) + 0.005)[0]:
                data = self.sock.recv(4096)
                if not data:
                    raise ConnectionError("the headphones closed the connection")
                self.steps.append({"received": data.hex()})
                self.driver.feed(data)
        return True

    def switch(self, mode):
        self.steps.append({"switch": mode})
        self.driver.set_mode(mode)
        return self.run(4, lambda: self.driver.state["mode"] == mode)

    def note_state(self):
        self.steps.append({"state": snapshot(self.driver)})


def run(*command):
    try:
        return subprocess.run(command, capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""


def connected():
    """[(address, name, services)] of the connected audio devices."""
    found = []
    for address in re.findall(r"^Device (\S+)", run("bluetoothctl", "devices", "Connected"), re.M):
        info = run("bluetoothctl", "info", address)
        services = re.findall(r"UUID:.*\(([0-9a-f-]{36})\)", info)
        name = re.search(r"^\s*Name: (.*)$", info, re.M)
        if name and any(s.startswith(AUDIO) for s in services):
            found.append((address, name[1].strip(), services))
    return found


def own_addresses():
    return re.findall(r"^Controller (\S+)", run("bluetoothctl", "list"), re.M)


def system():
    try:
        release = dict(re.findall(r'^(\w+)="?([^"\n]*)', pathlib.Path("/etc/os-release").read_text(), re.M))
    except OSError:
        release = {}
    versions = [release.get("PRETTY_NAME", "Linux")]
    for label, command in (("GNOME", "gnome-shell"), ("BlueZ", "bluetoothctl")):
        number = re.search(r"\d+(\.\d+)*", run(command, "--version"))
        if number:
            versions.append(f"{label} {number[0]}")
    return ", ".join(versions)


def helper_is_running(address):
    for path in pathlib.Path("/proc").glob("[0-9]*/cmdline"):
        try:
            command = path.read_bytes()
        except OSError:
            continue
        if b"budsd.py" in command and address.encode() in command:
            return True
    return False


def open_tape(address, name, services):
    """The first driver that gets an answer, or None."""
    channels = budsd.Channels(address)
    for driver_class in candidates(name, services):
        try:
            for sock, _ in budsd.attempts(address, name, services, driver_class, channels):
                tape = Tape(sock, driver_class, name)
                try:
                    tape.driver.start()
                    if tape.run(budsd.READY_TIMEOUT, lambda: tape.driver.ready):
                        tape.run(SETTLE)
                        return tape
                except OSError:
                    pass                    # not its protocol
                sock.close()
        except OSError as error:
            print(f"  {driver_class.id}: {error}")
    return None


# -- the conversation ---------------------------------------------------------
def yes(question):
    while True:
        answer = input(f"{question} [y/n] ").strip().lower()
        if answer in ("y", "yes", "n", "no"):
            return answer[0] == "y"


def describe(battery):
    parts = [f"{part} {value['level']} %" + (" (charging)" if value["charging"] else "")
             for part, value in battery.items() if value]
    return ", ".join(parts).replace("single ", "") or "nothing"


def examine(tape, ask):
    """Go through battery and modes. Returns what was wrong."""
    driver, wrong = tape.driver, []
    tape.note_state()
    if driver.has_battery:
        print("Battery:", describe(driver.state["battery"]))
        if not ask("Is that right, as far as you can tell?"):
            wrong.append("battery")
    first, modes = driver.state["mode"], list(driver.state["modes"])
    if modes:
        print("\nNow the noise modes. Put the headphones on.")
        order = [m for m in modes if m != first] + ([first] if first in modes else [])
        try:
            for mode in order:
                input(f"Press Enter to switch to: {NAMES[mode]} ") if ask is yes else None
                reported = tape.switch(mode)
                heard = ask(f"Did it change to {NAMES[mode]}?")
                if not (reported and heard):
                    wrong.append(NAMES[mode] + ("" if reported else " (not reported back)"))
                tape.note_state()
        finally:
            if first in modes and driver.state["mode"] != first:
                driver.set_mode(first)
    return wrong


def report(model, services, driver, wrong):
    print("\n--- copy from here into a headphone report ---")
    print("Model:", model)
    print("System:", system())
    print("Driver:", driver or "none of them got an answer")
    if wrong:
        print("Wrong:", ", ".join(wrong))
    print("Services:")
    for service in services:
        print(" ", service)
    print("--- to here ---\n")
    print("https://github.com/Zaz1324/gnome-headphones-control/issues/new/choose")


def main(args, ask=yes, folder=FOLDER):
    if len(args) != 1 or args[0].startswith("-"):
        raise Problem(__doc__.strip())
    model = " ".join(args[0].split())
    slug = re.sub(r"[^a-z0-9]+", "-", model.lower().replace("+", " plus")).strip("-")
    if not slug:
        raise Problem("Please give the brand and model in Latin letters.")
    target = folder / f"{slug}.json"
    if target.exists():
        raise Problem(f"{model} is already recorded in {target.name}. "
                      "If yours behaves differently, please open a headphone report.")

    devices = connected()
    if len(devices) != 1:
        raise Problem("Connect your headphones first." if not devices else
                      "Several headphones are connected. Leave only the ones you want to record.")
    address, name, services = devices[0]
    if helper_is_running(address):
        raise Problem("The tray icon or the GNOME extension is using the headphones. Turn it off while you record:\n"
                      "  tray icon: click Quit in its menu\n"
                      "  gnome-extensions disable headphones-control@zaz1324.github.io")

    print(f"Asking the {model} ...")
    tape = open_tape(address, name, services)
    if not tape:
        print("No driver got an answer. A report still helps: it shows which services the model has.")
        report(model, services, None, [])
        return 1
    with tape.sock:
        wrong = examine(tape, ask)
    if wrong:
        report(model, services, tape.driver.id, wrong)
        return 1

    recording = {"model": model, "driver": tape.driver.id, "system": system(), "date": time.strftime("%Y-%m"),
                 "services": services, "name": public_name(name), "steps": tape.steps}
    if not holds(recording):
        raise Problem("Everything worked, but the recording does not give the same result when replayed.\n"
                      "Please open a headphone report and mention this message.")
    recording = clean(recording, [address, *own_addresses()])
    folder.mkdir(exist_ok=True)
    target.write_text(json.dumps(recording, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"\nEverything works. Wrote {target.relative_to(folder.parent)}")
    text = left_text(recording)
    if text:
        print("This text is still in it. Do not send the file if any of it is private:")
        for piece in text:
            print("  " + piece)
    print("Next: open a pull request with this one file. CONTRIBUTING.md shows how.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except Problem as problem:
        sys.exit(str(problem))
    except OSError as error:
        sys.exit(f"Lost the headphones: {error}")
    except (KeyboardInterrupt, EOFError):
        sys.exit("\nStopped, nothing was written.")
