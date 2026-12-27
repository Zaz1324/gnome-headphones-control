import unittest

from link import Link
from drivers.soundcore import Soundcore, encode


def device(command, payload=b""):
    """As devicePacket() in Gadgetbridge's SoundcoreV1ResponseTest."""
    body = b"\xff\x09\x00\x00\x01" + command.to_bytes(2, "little") + (10 + len(payload)).to_bytes(2, "little") + bytes(payload)
    return body + bytes([sum(body) & 0xFF])


def info(offset=6, left=2, right=3, size=32):
    """Liberty layout from the same test (libertyDecodesBatteryScalingAndOffsetSixDeviceInfo)."""
    data = bytearray(size)
    data[2:4] = left, right
    data[offset:offset + 26] = b"01.0102.021234567890123456"
    return bytes(data)


def sport_info():
    """From the annotated example in SoundcoreSportX20Protocol.java. Its hex dump drops bytes
    (rows do not add up to the stated 143), so the annotated fields are placed at their stated
    offsets instead of copying it whole."""
    data = bytearray(info(left=5, right=5, size=143))
    data[110:116] = bytes.fromhex("086666323344")       # controls
    data[117:123] = bytes.fromhex("0230010100ff")       # audio mode mirror
    return bytes(data)


class SoundcoreTest(unittest.TestCase):
    def link(self, name):
        link = Link(Soundcore, name)
        link.driver.start()
        return link

    def test_handshake(self):
        link = self.link("soundcore P40i")
        for _, action in link.timers:
            action()
        self.assertEqual(link.sent, [bytes.fromhex("08ee00000001010a0002"),
                                     encode(0x0105), encode(0x8105)])
        self.assertEqual(self.link("soundcore Liberty 4 NC").timers, [])

    def test_battery_and_charging_split_frames(self):
        raw = device(0x0101, info()) + device(0x0301, bytes([1, 2, 3])) + device(0x0401, b"\x01\x00")
        for cut in range(len(raw)):
            link = self.link("soundcore Liberty 4 NC")
            link.driver.feed(raw[:cut])
            link.driver.feed(raw[cut:])
            battery = link.driver.state["battery"]
            self.assertEqual(battery["left"], {"level": 20, "charging": True})
            self.assertEqual((battery["right"]["level"], battery["case"]["level"]), (40, 60))

    def test_mode_read_and_set_keeps_other_settings(self):
        link = self.link("soundcore Liberty 4 NC")
        self.assertEqual(link.driver.state["modes"], ["anc", "off", "transparency"])
        link.driver.feed(device(0x0106, bytes([1, 0x20, 1, 0, 1])))
        self.assertEqual(link.driver.state["mode"], "transparency")
        link.driver.set_mode("anc")
        self.assertEqual(link.sent[-1], encode(0x8106, bytes([0, 0x20, 1, 0, 1, 1, 0])))
        link.driver.feed(device(0x8106))
        self.assertEqual(link.driver.state["mode"], "anc")

    def test_sport_x20_info(self):
        link = self.link("soundcore Sport X20")
        link.driver.feed(device(0x0101, sport_info()))
        self.assertEqual(link.driver.state["battery"]["left"]["level"], 100)
        self.assertEqual(link.driver.state["mode"], "off")
        link.driver.set_mode("transparency")
        self.assertEqual(link.sent[-1], encode(0x8106, bytes([1, 0x30, 1, 1, 0])))

    def test_q30_over_ear(self):
        link = self.link("Soundcore Q30")
        data = bytearray(60)
        data[0], data[35:39] = 4, bytes([0, 2, 1, 0])
        link.driver.feed(device(0x0101, data) + device(0x0301, b"\x01\x01"))
        self.assertEqual(link.driver.state["battery"]["single"]["level"], 80)
        self.assertIsNone(link.driver.state["battery"]["left"])
        link.driver.set_mode("off")
        self.assertEqual(link.sent[-1], encode(0x8106, bytes([2, 2, 1])))

    def test_a30i(self):
        link = self.link("soundcore A30i")
        data = bytearray(info(size=78, left=9, right=0))
        data[64], data[65], data[67], data[68], data[70] = 0, 0x35, 2, 1, 1
        link.driver.feed(device(0x0101, data))
        self.assertEqual(link.driver.state["mode"], "anc")
        self.assertEqual(link.driver.state["battery"]["left"]["level"], 100)
        link.driver.set_mode("anc")
        self.assertEqual(link.sent[-1], encode(0x8106, bytes([0, 0x35, 0, 2, 1, 0, 1])))
        link.driver.set_mode("adaptive")
        self.assertEqual(link.sent[-1], encode(0x8106, bytes([0, 0x35, 0, 1, 1, 0, 1])))

    def test_no_modes_and_unknown_models(self):
        link = self.link("soundcore P20i")
        link.driver.feed(device(0x0106, bytes([0, 0x10, 0, 1, 0])))
        self.assertEqual(link.driver.state["modes"], [])
        link = self.link("Something Else")
        self.assertEqual(link.driver.state["modes"], [])
        link.driver.feed(device(0x0106, bytes([2, 0x10, 0, 1, 0])))
        self.assertEqual(link.driver.state["mode"], "off")

    def test_garbage(self):
        link = self.link("soundcore P40i")
        link.driver.feed(b"junk\xff\x09\xff\xff\xff\xff\xff\xff\xff" + device(0x0101, b"abc") + device(0x0106))
        link.driver.feed(device(0x0101, info(offset=4)))
        self.assertEqual(link.driver.state["battery"]["right"]["level"], 60)

    def test_matching(self):
        for name in ("soundcore P3", "Soundcore  Q30", "soundcore Life Tune XR"):
            self.assertTrue(Soundcore.matches(name, []))
        for name in ("soundcore Motion 300", "Redmi Buds 6", "soundcore Flare"):
            self.assertFalse(Soundcore.matches(name, []))
        self.assertIn("0cf12d31-fac3-4553-bd80-d6832e7b3947", Soundcore.uuids)


if __name__ == "__main__":
    unittest.main()
