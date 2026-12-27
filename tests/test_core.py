import json
import pathlib
import errno
import random
import socket
import tempfile
import threading
import unittest
from unittest import mock

from link import Link
import budsd
import sdp
from drivers import BRANDS, candidates
from drivers.airpods import AirPods
from drivers.fastpair import FastPair

# Recorded from Redmi Buds 6 Lite, searching for 0x1101: four records match.
RECORDS = bytes.fromhex(
    "370000010d370000003c0900000a0001000309000135111cdf21fe2c25154fdb8886f12c4d67927c090004350c350319"
    "0100350519000308110900093508350619110109010237000000460900000a0001000609000135111c8a482a08550742"
    "acb673a88df48b3fc7090004350c35031901003505190003080c09000935083506191101090102090100250553707031"
    "00370000003b0900000a000100070900013503191101090004350c350319010035051900030812090009350835061911"
    "01090102090100250853707047656e3100370000003c0900000a0001000809000135111c0000fd2d0000100080000080"
    "5f9b34fb090004350c35031901003505190003081d09000935083506191101090102")

budsd_store = budsd.Store


class Core(unittest.TestCase):
    def test_fast_pair_recorded_stream(self):
        raw = bytes.fromhex("0301000392e10c" "030300034c53ff")
        for cut in range(len(raw)):
            link = Link(FastPair)
            link.driver.feed(raw[:cut]); link.driver.feed(raw[cut:])
            battery = link.driver.state["battery"]
            self.assertEqual((battery["left"]["level"], battery["right"]["level"], battery["case"]), (76, 83, None))

    def test_fast_pair_headset_and_charging(self):
        link = Link(FastPair)
        link.driver.feed(bytes.fromhex("03030001d0"))
        self.assertEqual(link.driver.state["battery"]["single"], {"level": 80, "charging": True})

    def test_sdp_picks_the_record_of_the_service_itself(self):
        for service, channel in (("1101", 18), ("fd2d", 29), (FastPair.uuids[0], 17), ("abcd", None)):
            self.assertEqual(sdp.channel_in(RECORDS, service), channel)

    def test_unknown_headphones_fall_back_to_fast_pair(self):
        self.assertEqual([d.id for d in candidates("Some Headset", [])], ["fastpair"])
        self.assertEqual([d.id for d in candidates("REDMI Buds 8 Lite", [])], ["redmi", "fastpair"])

    def test_channels_known_ones_first_then_the_query(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(sdp, "find_channel", return_value=12):
            redmi = candidates("Redmi Buds 6", [])[0]
            channels = budsd.Channels("AA", pathlib.Path(d))
            self.assertEqual(list(channels.options(redmi, redmi.uuids[0])), [29, 12])
            channels.remember(redmi.uuids[0], 12)
            self.assertEqual(list(budsd.Channels("AA", pathlib.Path(d)).options(redmi, redmi.uuids[0])), [12, 29])

    def test_store_keeps_devices_apart_and_migrates_version_1(self):
        with tempfile.TemporaryDirectory() as d:
            d = pathlib.Path(d)
            (d / "last.json").write_text('{"left": {"level": 5, "time": 1}, "case": {"level": 18, "time": 1}}')
            level = {"level": 80, "charging": False}
            budsd.Store("AA", "Redmi Buds 6 Lite", d).update({"left": level, "case": None})
            budsd.Store("BB", "WH-1000XM4", d).update({"single": level})
            last = json.loads((d / "last.json").read_text())
            self.assertEqual((last["AA"]["left"]["level"], last["AA"]["case"]["level"]), (80, 18))
            self.assertEqual(last["BB"]["single"]["level"], 80)
            self.assertEqual(json.loads((d / "history.jsonl").read_text().splitlines()[1])["name"], "WH-1000XM4")

    def test_each_name_finds_its_brand_only(self):
        for name, brand in {
                "Redmi Buds 5 Pro": "redmi", "Omar's AirPods Pro": "airpods", "Galaxy Buds2 Pro (1A2B)": "galaxy",
                "WH-1000XM5": "sony", "WF-1000XM4": "sony", "LinkBuds S": "sony", "soundcore Liberty 4 NC": "soundcore",
                "Nothing ear (1)": "nothing", "CMF Buds Pro 2": "nothing", "HUAWEI FreeBuds Pro 3": "huawei",
                "OPPO Enco Air2": "oppo", "realme Buds T110": "oppo", "Bose QC 35 II": "bose",
                "EarFun Air Pro 4": "earfun", "Space Travel 2": "moondrop"}.items():
            self.assertEqual([d.id for d in candidates(name, [])], [brand, "fastpair"], name)
        for name in ("JBL Tune 770NC", "Galaxy Watch6", "HUAWEI WATCH GT", "soundcore Motion 300", "Redmi Watch 3"):
            self.assertEqual([d.id for d in candidates(name, [])], ["fastpair"], name)

    def test_no_driver_breaks_on_random_bytes(self):
        rng = random.Random(1)
        names = {"galaxy": "Galaxy Buds2 Pro", "soundcore": "soundcore R50i NC", "sony": "WF-1000XM4"}
        for driver in BRANDS + [FastPair]:
            link = Link(driver, names.get(driver.id, ""))
            link.driver.start()
            seen = b"".join(link.sent) or b"\x03\x03\x00\x03"
            for _ in range(3000):
                piece = bytearray(seen[rng.randrange(len(seen)):][:rng.randrange(1, 40)])
                piece[rng.randrange(len(piece))] = rng.randrange(256)
                try:
                    link.driver.feed(bytes(piece) + rng.randbytes(rng.randrange(12)))
                except ConnectionError:
                    pass
            for part in link.driver.state["battery"].values():
                self.assertTrue(part is None or 0 <= part["level"] <= 100)

    def test_runtime_end_to_end_with_a_pretend_device(self):
        ours, theirs = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        sent = []

        def device():
            sent.append(theirs.recv(100)); theirs.send(bytes.fromhex("01000400"))
            sent.append(theirs.recv(100)); theirs.send(bytes.fromhex("040004002b00"))
            sent.append(theirs.recv(100)); theirs.send(bytes.fromhex("0400040004000101015002" "01"))

        thread = threading.Thread(target=device)
        remembered, lines = [], []
        with tempfile.TemporaryDirectory() as d, ours, theirs, \
                mock.patch.object(budsd, "Store", lambda mac, name: budsd_store(mac, name, pathlib.Path(d))), \
                mock.patch("builtins.print", lambda *a, **k: lines.append(a[0])):
            thread.start()
            with self.assertRaises(SystemExit):
                budsd.Session(AirPods, ours, "AA", "AirPods Max", True, lambda: remembered.append(1)).run()
            thread.join()
            self.assertIn("single", (pathlib.Path(d) / "last.json").read_text())
        self.assertEqual((len(sent), remembered), (3, [1]))
        self.assertEqual(json.loads(lines[-1])["battery"]["single"]["level"], 80)

    def test_a_driver_that_gets_hung_up_on_makes_way_for_the_next(self):
        tried = []

        class Refused:
            reported = False

            def __init__(self, driver, *args):
                self.driver = driver

            def run(self):
                tried.append(self.driver.id)
                if self.driver.id != "fastpair":
                    raise ConnectionResetError(errno.ECONNRESET, "reset")
                return True

        with mock.patch.object(budsd, "Session", Refused), \
                mock.patch.object(budsd, "attempts", lambda *a: [(mock.MagicMock(), None)]):
            budsd.main(["AA", "WH-1000XM4", ""])
        self.assertEqual(tried, ["sony", "fastpair"])

    def test_sdp_ignores_an_impossible_channel(self):
        def record(channel):
            service = b"\x35\x03\x19\x11\x01"
            protocols = b"\x35\x07\x35\x05\x19\x00\x03\x08" + bytes([channel])
            body = b"\x09\x00\x01" + service + b"\x09\x00\x04" + protocols
            body = b"\x35" + bytes([len(body)]) + body
            return b"\x35" + bytes([len(body)]) + body
        self.assertEqual(sdp.channel_in(record(17), "1101"), 17)
        self.assertIsNone(sdp.channel_in(record(200), "1101"))


if __name__ == "__main__":
    unittest.main()
