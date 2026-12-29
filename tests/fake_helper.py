"""Stands in for budsd.py: the same commands and states, without Bluetooth."""
import json
import os
import sys

mac, name = sys.argv[1:3]
if "FAKE_LINK" in os.environ:           # tells fake_desktop.py that the link is in use
    with open(os.environ["FAKE_LINK"], "w") as file:
        file.write(str(os.getpid()))
modes = ["anc", "off", "transparency"] if "Redmi" in name else []
state = {"driver": "fake", "modes": modes, "mode": "off" if modes else None, "touch": False, "battery": {
    "left": {"level": 85, "charging": False}, "right": {"level": 72, "charging": False},
    "case": {"level": 40, "charging": True}, "single": None}}
if not modes:
    state["battery"] = {"left": None, "right": None, "case": None, "single": {"level": 60, "charging": False}}
print(json.dumps(state), flush=True)
for line in sys.stdin:
    command = json.loads(line)
    if command.get("mode") in modes:
        state["mode"] = command["mode"]
    if "test-left" in command:
        state["battery"]["left"]["level"] = command["test-left"]
    if "crash" in command:
        sys.exit(1)
    print(json.dumps(state), flush=True)
