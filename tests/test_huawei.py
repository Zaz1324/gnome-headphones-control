import unittest

from link import Link
from drivers.huawei import Huawei, encode

# All hex below: OpenFreebuds driver/huawei/test (test_battery, test_buds_se4, test_buds7i, test_framing)
BATTERY_REQUEST = bytes.fromhex("5a0009000108010002000300fbb9")
BATTERY = bytes.fromhex("5a001b000108010164020364645403030000000402140a0502000006010aa8e1")
BATTERY_PUSH = bytes.fromhex("5a001b000127010162020362645403030000000402140a0502000006010ac257")
BATTERY_CHARGING = bytes.fromhex("5a0014000108010140020310203003030001000402140a1461")
BATTERY_LEGACY = bytes.fromhex("5a0009000108010140030100ed2e")
MODE_REQUEST = bytes.fromhex("5a0007002b2a010002001d33")
DYNAMIC = bytes.fromhex("5a0007002b2a010203015043")
COMFORT = bytes.fromhex("5a0007002b2a010201013621")
AWARE = bytes.fromhex("5a0007002b2a010202025311")
OFF = bytes.fromhex("5a0007002b2a010200001531")
SET_AWARE = bytes.fromhex("5a0007002b04010202ffaabf")
SET_DYNAMIC = bytes.fromhex("5a0007002b0401020103d17f")
SET_DONE = bytes.fromhex("5a0006002b040201003171")


class HuaweiTest(unittest.TestCase):
    def test_start_and_retry(self):
        link = Link(Huawei, "HUAWEI FreeBuds SE 4 ANC")
        link.driver.start()
        self.assertEqual(link.sent, [BATTERY_REQUEST, MODE_REQUEST])
        link.timers[-1][1]()
        self.assertEqual(len(link.sent), 4)

    def test_battery(self):
        link = Link(Huawei, "HUAWEI FreeBuds 5i")
        link.driver.feed(BATTERY)
        link.driver.feed(BATTERY_PUSH)
        battery = link.driver.state["battery"]
        self.assertEqual([battery[p]["level"] for p in ("left", "right", "case")], [98, 100, 84])
        link.driver.feed(BATTERY_CHARGING)
        self.assertEqual(link.driver.state["battery"]["right"], {"level": 32, "charging": True})
        link = Link(Huawei, "HUAWEI FreeBuds Studio")
        link.driver.feed(BATTERY_LEGACY)
        self.assertEqual(link.driver.state["battery"]["single"], {"level": 64, "charging": False})

    def test_modes(self):
        link = Link(Huawei, "HUAWEI FreeBuds 6i")
        for raw, mode in ((DYNAMIC, "anc"), (AWARE, "transparency"), (OFF, "off"), (COMFORT, "anc")):
            link.driver.feed(raw)
            self.assertEqual(link.driver.state["mode"], mode)
        link.driver.set_mode("transparency")
        self.assertEqual(link.sent[-1], SET_AWARE)
        link.driver.feed(SET_DONE)
        self.assertEqual(link.sent[-1], MODE_REQUEST)

    def test_explicit_level(self):
        link = Link(Huawei, "HONOR Earbuds X10 Pro")
        link.driver.set_mode("anc")
        self.assertEqual(link.sent[-1], SET_DYNAMIC)
        link.driver.feed(COMFORT)
        link.driver.set_mode("anc")
        self.assertEqual(link.sent[-1], bytes.fromhex("5a0007002b0401020101f13d"))

    def test_split_glued_garbage(self):
        reply = bytes.fromhex("5a00090001397f04000186a0ddb3")
        stream = b"\x00Z\xff" + reply + DYNAMIC + BATTERY
        for cut in range(len(stream)):
            link = Link(Huawei, "HUAWEI FreeBuds 6i")
            link.driver.feed(stream[:cut])
            link.driver.feed(stream[cut:])
            self.assertEqual((link.driver.state["mode"], link.driver.ready), ("anc", True))
        link = Link(Huawei, "HUAWEI FreeBuds 6i")
        link.driver.feed(BATTERY[:-1] + b"\x00" + encode(b"\x2b\x2a", [(1, b"\x09")]))
        self.assertFalse(link.driver.ready)

    def test_no_anc_model(self):
        link = Link(Huawei, "HUAWEI FreeBuds SE 2")
        link.driver.start()
        link.driver.feed(DYNAMIC)
        self.assertEqual((link.sent, link.driver.state["modes"]), ([BATTERY_REQUEST], []))


if __name__ == "__main__":
    unittest.main()
