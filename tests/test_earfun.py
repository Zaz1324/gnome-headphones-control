import unittest

from link import Link
from drivers.earfun import EarFun

h = bytes.fromhex


class EarFunTest(unittest.TestCase):
    def link(self, name="EarFun Air Pro 4"):
        link = Link(EarFun, name)
        link.driver.start()
        return link

    def test_handshake(self):
        # frames built by hand from EarFunPacket.encode()
        self.assertEqual(self.link().sent, [h("ff040000000a0306"), h("ff040000000a0307"),
                                            h("ff040000000a0317"), h("ff040000000a0315")])
        self.assertEqual(self.link("EarFun Air S").sent, [h("ff040000000a0306"), h("ff040000000a0307")])

    def test_battery(self):
        link = self.link()
        link.driver.feed(h("ff030002000a03070064"))     # Gadgetbridge EarFunProtocolTest
        self.assertEqual(link.driver.state["battery"]["right"]["level"], 100)
        link.driver.feed(h("ff040002000a83060050"))     # hand-made, with the ack bit
        link.driver.feed(h("ff040002000a03170000"))     # 0: unknown
        self.assertEqual(link.driver.state["battery"]["left"]["level"], 80)
        self.assertIsNone(link.driver.state["battery"]["case"])

    def test_mode_split_and_set(self):
        raw = h("ff040002000a03150002")       # payload from EarFunResponseHandlerTest
        for cut in range(len(raw)):
            link = self.link()
            link.driver.feed(raw[:cut])
            link.driver.feed(raw[cut:])
            self.assertEqual(link.driver.state["mode"], "transparency")
        link.driver.set_mode("anc")
        self.assertEqual(link.sent[-1], h("ff040001000a031401"))
        link.timers[-1][1]()
        self.assertEqual(link.sent[-1], h("ff040000000a0315"))

    def test_air_s_has_no_modes(self):
        link = self.link("EarFun Air S")
        link.driver.feed(h("ff040002000a03150001"))
        self.assertEqual(link.driver.state["modes"], [])

    def test_garbage(self):
        link = self.link()
        link.driver.feed(h("00ffff12ff040000000a0306") + b"junk" + h("ff030002000a03060032"))
        self.assertEqual(link.driver.state["battery"]["left"]["level"], 50)

    def test_matching(self):
        self.assertTrue(EarFun.matches("EarFun Free Pro 3", []))
        self.assertFalse(EarFun.matches("EarFun UBOOM L", []))


if __name__ == "__main__":
    unittest.main()
