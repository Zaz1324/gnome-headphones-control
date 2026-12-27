import unittest

from link import Link
from drivers.nothing import Nothing, crc16


def reply(command, *payload, control=0x0160):
    """Built by hand from NothingProtocol.encodeMessage."""
    frame = (b"\x55" + control.to_bytes(2, "little") + command.to_bytes(2, "little")
             + bytes([len(payload), 0, 1, *payload]))
    return frame + crc16(frame)


class NothingTest(unittest.TestCase):
    def test_crc_matches_source_samples(self):
        # NothingProtocolTest: outgoing equalizer and ultra bass frames
        for sample in ("5560011df00200140200ebcd", "55600151f0020070010426e5"):
            raw = bytes.fromhex(sample)
            self.assertEqual(crc16(raw[:-2]), raw[-2:])

    def test_handshake(self):
        link = Link(Nothing, "Ear (2)")
        link.driver.start()
        self.assertEqual([s[:-2].hex() for s in link.sent], ["55205107c0000000", "5520011ec0000000"])
        link = Link(Nothing, "CMF Buds 2a")
        link.driver.start()
        self.assertEqual([s[:-2].hex() for s in link.sent], ["55605107c0000000", "5560011ec0000001"])

    def test_battery_and_modes(self):
        link = Link(Nothing, "CMF Buds 2 Plus")
        link.driver.feed(reply(0x4007, 3, 2, 90, 3, 0x80 | 85, 4, 50))
        battery = link.driver.state["battery"]
        self.assertEqual(battery["right"], {"level": 85, "charging": True})
        self.assertEqual((battery["left"]["level"], battery["case"]["level"]), (90, 50))
        link.driver.feed(reply(0x401E, 1, 3, 0))
        self.assertEqual(link.driver.state["mode"], "anc")
        link.driver.feed(reply(0xE003, 1, 7, 0))
        self.assertEqual(link.driver.state["mode"], "transparency")
        link.driver.set_mode("anc")             # the last reported strength, light
        self.assertEqual(link.sent[-1][:-2].hex(), "5520010ff0030000010300")
        link.timers[-1][1]()
        self.assertEqual(link.sent[-1][3:5], b"\x1e\xc0")

    def test_default_strength(self):
        link = Link(Nothing, "Ear (2)")
        link.driver.set_mode("anc")
        self.assertEqual(link.sent[0][8:11], b"\x01\x01\x00")

    def test_split_recorded_and_garbage(self):
        # NothingProtocolTest.testDecode...: equalizer and ultra bass replies, ignored here
        recorded = bytes.fromhex("5560015040010060057f43" "5560014e4002001b00028071")
        stream = b"\x00\x55\x00\x00" + recorded + reply(0xE001, 1, 2, 40)
        for cut in range(len(stream)):
            link = Link(Nothing, "Ear (2)")
            link.driver.feed(stream[:cut])
            link.driver.feed(stream[cut:])
            self.assertEqual(link.driver.state["battery"]["left"]["level"], 40)
        link = Link(Nothing, "Ear (2)")
        link.driver.feed(reply(0x401E, 1, 9, 0) + reply(0x401E, 1) + reply(0x4007) + b"junk")
        self.assertEqual((link.driver.state["mode"], link.driver.ready), (None, False))

    def test_names(self):
        for name in ("Nothing ear (1)", "Ear (stick)", "CMF Buds Pro 2", "Nothing Ear (a)"):
            self.assertTrue(Nothing.matches(name, []), name)
        for name in ("CMF Watch Pro 2", "Nothing Phone (2)", "Redmi Buds 6"):
            self.assertFalse(Nothing.matches(name, []), name)


if __name__ == "__main__":
    unittest.main()
