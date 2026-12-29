"""Replays every file in recordings/, and checks the tool that makes them."""
import contextlib
import io
import json
import pathlib
import socket
import sys
import tempfile
import threading
import unittest
from unittest import mock

import link     # noqa: F401  (puts the helper on the path)

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "tools"))
import record
from drivers import redmi

ADDRESS = "A1:B2:C3:D4:E5:F6"
SERVICES = ["0000110b-0000-1000-8000-00805f9b34fb", *redmi.Redmi.uuids]


class Recordings(unittest.TestCase):
    def test_every_recorded_model_still_works(self):
        for path in sorted(record.FOLDER.glob("*.json")):
            with self.subTest(path.name):
                text = path.read_text(encoding="utf-8")
                recording = json.loads(text)
                self.assertNotRegex(text, r"(?i)\b([0-9a-f]{2}[:-]){5}[0-9a-f]{2}\b", "Bluetooth address")
                results = record.replay(recording)
                self.assertTrue(results, "no state to compare")
                for expected, actual in results:
                    self.assertEqual(actual, expected)


class PretendRedmi(threading.Thread):
    """Speaks the protocol from the outside: handshake, battery, modes, a serial number."""

    def __init__(self, sock, deaf_to=()):
        super().__init__(daemon=True)
        self.sock, self.deaf_to, self.mode = sock, deaf_to, 0
        self.switched = []

    def run(self):
        frames = redmi.FrameBuffer()
        with contextlib.suppress(OSError):          # the test is over
            while data := self.sock.recv(4096):
                for kind, opcode, seq, body in frames.feed(data):
                    self.answer(kind, opcode, seq, body)

    def answer(self, kind, opcode, seq, body):
        def send(kind, opcode, body):
            self.sock.sendall(redmi.encode(kind, opcode, seq, body))
        if not kind & 0x40:
            return
        if opcode == redmi.OP_AUTH_CHALLENGE:
            send(redmi.RESPONSE, opcode, b"\x01" + redmi.challenge_response(body[1:17]))
        elif opcode == redmi.OP_AUTH_CONFIRM:
            send(redmi.REQUEST, opcode, b"\x01\x00")
        elif opcode == redmi.OP_DEVICE_INFO:
            serial, address = b"SERIAL12345", bytes.fromhex(ADDRESS.replace(":", ""))
            send(redmi.RESPONSE, opcode, bytes([len(serial) + 1, 0x01]) + serial
                 + bytes([7, 0x02]) + address + bytes.fromhex("0407575cff"))
        elif opcode == redmi.OP_RUN_INFO:
            send(redmi.RESPONSE, opcode, bytes([2, 0x09, self.mode]))
        elif opcode == redmi.OP_VENDOR_SET and redmi.MODES[body[2]] not in self.deaf_to:
            self.mode = body[2]
            self.switched.append(redmi.MODES[self.mode])
            send(redmi.REQUEST, redmi.OP_REPORT_STATUS, bytes([2, 0x04, self.mode]))


class Tool(unittest.TestCase):
    def record(self, ask=lambda question: True, name="Sam's REDMI Buds 6 Lite", device=True, **options):
        ours, theirs = socket.socketpair()
        self.addCleanup(theirs.close)
        self.addCleanup(ours.close)
        self.device = PretendRedmi(theirs, **options)
        self.device.start()
        folder = pathlib.Path(tempfile.mkdtemp()) / "recordings"
        out = io.StringIO()
        with mock.patch.object(record, "connected", lambda: [(ADDRESS, name, SERVICES)]), \
                mock.patch.object(record, "own_addresses", lambda: ["11:22:33:44:55:66"]), \
                mock.patch.object(record, "helper_is_running", lambda address: False), \
                mock.patch.object(record, "SETTLE", 0.2), \
                mock.patch.object(record, "system", lambda: "Test 1, GNOME 50"), \
                mock.patch.object(record.budsd, "attempts",
                                  lambda *a: [(ours, None)] if device and a[3].id == "redmi" else []), \
                contextlib.redirect_stdout(out):
            code = record.main(["Redmi Buds 6 Lite"], ask, folder)
        self.out = out.getvalue()
        return code, list(folder.glob("*.json"))

    def test_a_working_model_becomes_a_replayable_file(self):
        code, files = self.record()
        self.assertEqual((code, [f.name for f in files]), (0, ["redmi-buds-6-lite.json"]))
        text = files[0].read_text()
        recording = json.loads(text)
        results = record.replay(recording)
        self.assertEqual(len(results), 4)
        self.assertTrue(all(expected == actual for expected, actual in results))
        self.assertEqual(results[0][1]["battery"]["left"]["level"], 87)
        self.assertEqual(sorted(self.device.switched), ["anc", "off", "transparency"])
        self.assertEqual(results[0][1]["mode"], results[-1][1]["mode"], "ends in the mode it began with")

    def test_nothing_private_is_written(self):
        _, files = self.record()
        text = files[0].read_text()
        raw = b"".join(bytes.fromhex(s.get("received", "")) for s in json.loads(text)["steps"])
        self.assertNotIn(b"SERIAL", raw)
        self.assertNotIn(bytes.fromhex(ADDRESS.replace(":", "")), raw)
        self.assertNotIn("Sam", text)
        self.assertNotIn("Sam", self.out)
        self.assertNotIn(ADDRESS, text + self.out)

    def test_a_changed_driver_is_noticed(self):
        _, files = self.record()
        recording = json.loads(files[0].read_text())
        self.assertTrue(record.holds(recording))
        with mock.patch.object(redmi, "batteries", lambda value: {"left": None}):
            self.assertFalse(record.holds(recording))
        with mock.patch.object(redmi.Redmi, "names", "something else"), \
                mock.patch.object(redmi.Redmi, "uuids", ()):
            self.assertFalse(record.holds(recording))

    def test_a_wrong_answer_gives_a_report_and_no_file(self):
        code, files = self.record(ask=lambda question: "transparency" not in question)
        self.assertEqual((code, files), (1, []))
        self.assertRegex(self.out, r"Wrong: transparency\n")

    def test_a_mode_the_headphones_ignore_gives_a_report(self):
        with mock.patch.object(record.Tape, "switch", autospec=True, side_effect=self.quick_switch):
            code, files = self.record(deaf_to=("anc", "transparency"))
        self.assertEqual((code, files), (1, []))
        self.assertIn("(not reported back)", self.out)

    @staticmethod
    def quick_switch(tape, mode):
        tape.driver.set_mode(mode)
        return tape.run(0.2, lambda: tape.driver.state["mode"] == mode)

    def test_no_driver_still_gives_a_report(self):
        code, files = self.record(device=False)
        self.assertEqual((code, files), (1, []))
        self.assertIn("none of them got an answer", self.out)
        self.assertIn(SERVICES[1], self.out)

    def test_an_address_that_is_needed_stops_everything(self):
        recording = {"model": "Some Headset", "driver": "fastpair", "services": [], "steps": [
            {"received": "03030003" "4c53ff"},
            {"state": {"battery": {"left": {"level": 76, "charging": False}, "right": {"level": 83, "charging": False},
                                   "case": None, "single": None}, "modes": [], "mode": None}}]}
        self.assertTrue(record.holds(recording))
        with self.assertRaises(record.Problem):
            record.clean(recording, ["03:03:00:03:4C:53"])

    def test_fast_pair_address_is_blanked(self):
        recording = {"model": "Some Headset", "driver": "fastpair", "services": [], "steps": [
            {"received": "03020006" "0a1b2c3d4e5f" "03030003" "4c53ff"},
            {"state": {"battery": {"left": {"level": 76, "charging": False}, "right": {"level": 83, "charging": False},
                                   "case": None, "single": None}, "modes": [], "mode": None}}]}
        cleaned = record.clean(recording, [])
        self.assertEqual(cleaned["steps"][0]["received"], "03020006" "000000000000" "03030003" "4c53ff")

    def test_public_name(self):
        for name, public in {"Sam's AirPods Pro": "AirPods Pro", "Ömer’in AirPods Max": "AirPods Max",
                             "Galaxy Buds2 Pro (1A2B)": "Galaxy Buds2 Pro", "Nothing ear (1)": "Nothing ear (1)",
                             "WH-1000XM4": "WH-1000XM4"}.items():
            self.assertEqual(record.public_name(name), public)

    def test_finding_connected_headphones(self):
        info = {"devices": f"Device {ADDRESS} My Buds\nDevice 11:11:11:11:11:11 Mouse\n",
                ADDRESS: "\tName: REDMI Buds 6 Lite\n\tAlias: My Buds\n"
                         "\tUUID: Audio Sink                (0000110b-0000-1000-8000-00805f9b34fb)\n",
                "11:11:11:11:11:11": "\tName: Mouse\n\tUUID: HID (00001124-0000-1000-8000-00805f9b34fb)\n"}
        with mock.patch.object(record, "run", lambda *c: info[c[1] if c[1] == "devices" else c[2]]):
            self.assertEqual(record.connected(), [(ADDRESS, "REDMI Buds 6 Lite", SERVICES[:1])])


if __name__ == "__main__":
    unittest.main()
