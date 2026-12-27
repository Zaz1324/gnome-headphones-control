# SPDX-License-Identifier: AGPL-3.0-or-later
"""Bose driver. "GB test" vectors come from Gadgetbridge's BoseProtocolTest."""
import unittest

from link import Link
from drivers.bose import Bose


def raw(text):
    return bytes.fromhex(text)


class BoseTest(unittest.TestCase):
    def test_handshake(self):                    # GB test
        link = Link(Bose, "Bose QC 35 II")
        link.driver.start()
        self.assertEqual(link.sent, [raw("00010100"), raw("090202020137"), raw("02020100"), raw("01060100")])

    def test_battery_split_and_glued(self):
        stream = raw("0202030150" "010503030b0501" "00010300")    # GB parser test
        for cut in range(len(stream)):
            link = Link(Bose, "Bose QC 35 II")
            link.driver.feed(stream[:cut])
            link.driver.feed(stream[cut:])
            self.assertEqual(link.driver.state["battery"]["single"], {"level": 80, "charging": False})

    def test_mode_read_and_set(self):
        link = Link(Bose, "Bose QC 35 II")
        link.driver.feed(raw("01060302" "030b"))       # payload: GB test testDecodeAnrLevel
        self.assertEqual((link.driver.state["mode"], link.driver.state["modes"]), ("anc", ["anc", "off"]))
        link.driver.feed(raw("01060302" "000b"))
        self.assertEqual(link.driver.state["mode"], "off")
        link.driver.set_mode("anc")                    # keeps "low"; GB test setAnr
        link.driver.set_mode("off")
        link.driver.set_mode("transparency")
        self.assertEqual(link.sent, [raw("0106020103"), raw("0106020100")])

    def test_nc700_has_no_modes(self):
        link = Link(Bose, "LE-Bose NC 700 HP")
        link.driver.start()
        link.driver.feed(raw("01060302010b"))
        self.assertEqual(link.driver.state["modes"], [])
        self.assertEqual(len(link.sent), 3)

    def test_garbage(self):                      # hand
        link = Link(Bose, "Bose QC 35 II")
        for junk in ("", "0202", "0106040105", "02020300", "02020301ff", "01060301ff", "ff" * 600):
            link.driver.feed(raw(junk))
        self.assertIsNone(link.driver.state["mode"])
        self.assertIsNone(link.driver.state["battery"]["single"])

    def test_names(self):
        for name in ("Bose QC 35 II", "Bose NC 700 Headphones"):
            self.assertTrue(Bose.matches(name, []))
        for name in ("Bose QuietComfort Ultra", "WH-1000XM4"):
            self.assertFalse(Bose.matches(name, []))


if __name__ == "__main__":
    unittest.main()
