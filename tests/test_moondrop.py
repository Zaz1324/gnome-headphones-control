import unittest

from link import Link
from drivers.moondrop import Moondrop

h = bytes.fromhex       # all frames hand-made from GaiaPacket.encode(): no recordings exist


class MoondropTest(unittest.TestCase):
    def link(self):
        link = Link(Moondrop, "MOONDROP Space Travel 2")
        link.driver.start()
        return link

    def test_handshake(self):
        self.assertEqual(self.link().sent, [h("ff040000001d1003")])

    def test_mode_split(self):
        raw = h("ff040001001d110302")
        for cut in range(len(raw)):
            link = self.link()
            link.driver.feed(raw[:cut])
            link.driver.feed(raw[cut:])
            self.assertEqual(link.driver.state["mode"], "transparency")
            self.assertTrue(link.driver.ready)

    def test_set(self):
        link = self.link()
        for mode, mask in (("off", 1), ("anc", 2), ("transparency", 4)):
            link.driver.set_mode(mode)
            self.assertEqual(link.sent[-1], h("ff040001001d1004") + bytes([mask]))

    def test_garbage(self):
        link = self.link()
        link.driver.feed(b"junk\xff\x00" + h("ff040001001d110307") + h("ff040000001d1103") + h("ff040001001d118101"))
        self.assertFalse(link.driver.ready)
        link.driver.feed(h("ff040001001d110300"))
        self.assertEqual(link.driver.state["mode"], "off")

    def test_matching(self):
        self.assertTrue(Moondrop.matches("Space Travel 2 Ultra", []))
        self.assertFalse(Moondrop.matches("Moondrop Space Travel", []))
        self.assertFalse(Moondrop.matches("Other", list(Moondrop.uuids)))


if __name__ == "__main__":
    unittest.main()
