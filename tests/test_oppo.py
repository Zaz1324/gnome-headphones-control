import unittest

from link import Link
from drivers.oppo import Oppo

# Recorded: OppoHeadphonesSupportTest.testMultipleResponses (touch config + battery, glued)
TOUCH_AND_BATTERY = bytes.fromhex(
    "AA4100000881013A00000E010100000101010101010205010103000101040C010105000101060002010000020101"
    "0102010206020103000201040B0201050002010600AA0F000006810208000003016402640346")


def reply(command, *payload):
    """Built by hand from OppoHeadphonesSupport.encodeCommand."""
    return (bytes([0xAA, 7 + len(payload), 0, 0]) + command.to_bytes(2, "little")
            + bytes([0, len(payload), 0, *payload]))


class OppoTest(unittest.TestCase):
    def test_recorded_battery_split(self):
        for cut in range(len(TOUCH_AND_BATTERY)):
            link = Link(Oppo, "OPPO Enco Air2")
            link.driver.feed(TOUCH_AND_BATTERY[:cut])
            link.driver.feed(TOUCH_AND_BATTERY[cut:])
            battery = link.driver.state["battery"]
            self.assertEqual([battery[p]["level"] for p in ("left", "right", "case")], [100, 100, 70])

    def test_handshake_waits_for_replies(self):
        link = Link(Oppo, "realme Buds T200")
        link.driver.start()
        self.assertEqual(link.sent, [bytes.fromhex("aa0700000601000000")])
        link.driver.feed(reply(0x8106, 0, 1, 1, 0xD0))
        self.assertEqual(link.driver.state["battery"]["left"], {"level": 80, "charging": True})
        self.assertEqual(link.sent[-1], bytes.fromhex("aa0900000c010102000101"))
        link.timers[-1][1]()        # no answer: move on
        self.assertEqual(link.sent[-1], bytes.fromhex("aa0b00000502020400 09010203".replace(" ", "")))

    def test_mode_read_notify_set(self):
        link = Link(Oppo, "realme Buds Air6 Pro")
        driver = link.driver
        driver.feed(reply(0x810C, 0, 1, 1, 0x04))
        self.assertEqual(driver.state["mode"], "anc")
        driver.feed(reply(0x0204, 3, 1, 1, 2))
        self.assertEqual(driver.state["mode"], "transparency")
        driver.set_mode("anc")      # the last reported level, "low"
        self.assertEqual(link.sent[-1], bytes.fromhex("aa0a000004040003 00010104".replace(" ", "")))
        driver.feed(reply(0x8404, 0))
        self.assertEqual(link.sent[-1][4:6], b"\x0c\x01")

    def test_default_level_and_unknown_models(self):
        link = Link(Oppo, "realme Buds T200")
        link.driver.set_mode("anc")
        self.assertEqual(link.sent[0][-3:], b"\x01\x01\x08")
        link = Link(Oppo, "OPPO Enco X9")
        self.assertEqual(link.driver.state["modes"], [])
        link.driver.feed(reply(0x810C, 0, 1, 1))
        self.assertEqual(link.driver.state["mode"], "off")
        self.assertEqual(Link(Oppo, "realme Buds T100").driver.anc, False)

    def test_garbage(self):
        link = Link(Oppo, "OPPO Enco Air")
        # Gadgetbridge issue 4672 sample: a frame whose inner length is wrong
        link.driver.feed(bytes.fromhex("AA370000040203350000") + bytes(45))
        link.driver.feed(b"junk\xaa\xff\xff\xaa\x02ab" + reply(0x8106, 1, 0))
        self.assertFalse(link.driver.ready)
        link.driver.feed(reply(0x8106, 0, 1, 2, 55))
        self.assertEqual(link.driver.state["battery"]["right"]["level"], 55)


if __name__ == "__main__":
    unittest.main()
