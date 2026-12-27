import binascii
import unittest

from link import Link
from drivers.galaxy import Galaxy

# Recordings: GalaxyBudsClient.Tests/TestData/ExtendedStatusUpdate/<model>_rev<n>.bin
RECORDED = {
    "Galaxy Buds (1A2B)": ("fe0112610300465f0100000000020107002201a575ee", 70, 95, None, "off"),
    "Galaxy Buds+ (1A2B)": ("fd1b10610d00575401001165000000030022010401040100000003001e55dd", 87, 84, None, "off"),
    "Galaxy Buds Live (1A2B)": ("fd1c106109010f610100116400000022010017011701000003001000000281dd", 15, 97, 100, "anc"),
    "Galaxy Buds Pro (1A2B)": ("fd290c610a02595e010113640001002200002a012a010100035500020100000200"
                               "1000010000220200009d24dd", 89, 94, 100, "off"),
    "Buds2": ("fd2810610a0364640101113300033f2201003c013c01020003660001001000000000110201010000"
              "00bea3dd", 100, 100, 51, "anc"),
    "Galaxy Buds2 Pro": ("fd3100610d046464010033580001bf220001460146010000033500030010010101013203"
                         "010101000cae0100030001000101b637dd", 100, 100, 88, "off"),
    "Galaxy Buds FE": ("fd31106102063a590100110000008f3300004a014a0103000465000100100000010111030000"
                       "0000e80300009d0e1d005000c2cfdd", 58, 89, None, "off"),
    "Galaxy Buds4 Pro": ("fd411061040d4659010111000000ff220100670167010700049a00020410000000001102"
                         "000000000000000000000000000000000101000000ff01010000000c00013825dd",
                         70, 89, None, "anc"),
}


def frame(msg_id, *payload):
    """Built by hand from SppMessage.Encode."""
    body = bytes([msg_id, *payload])
    return (bytes([0xFD, len(body) + 2, 0]) + body
            + binascii.crc_hqx(body, 0).to_bytes(2, "little") + b"\xdd")


def levels(link):
    return tuple(v and v["level"] for v in (link.driver.state["battery"][p] for p in ("left", "right", "case")))


class GalaxyTest(unittest.TestCase):
    def test_recorded_extended_status(self):
        for name, (raw, left, right, case, mode) in RECORDED.items():
            with self.subTest(name):
                link = Link(Galaxy, name)
                link.driver.feed(bytes.fromhex(raw))
                self.assertEqual(levels(link), (left, right, case))
                self.assertEqual(link.driver.state["mode"], mode)
                self.assertEqual(len(link.sent), 1)         # manager info

    def test_manager_info_bytes(self):
        for name, start in (("Galaxy Buds (1A2B)", "fe0006880101 22"), ("Galaxy Buds FE", "fd060088010122")):
            link = Link(Galaxy, name)
            link.driver.feed(bytes.fromhex(RECORDED[name][0]))
            self.assertEqual(link.sent[0][:7], bytes.fromhex(start))

    def test_split_glued_and_garbage(self):
        raw = bytes.fromhex(RECORDED["Buds2"][0])
        for cut in range(len(raw)):
            link = Link(Galaxy, "Buds2")
            link.driver.feed(b"\x00\xfe\xdd" + raw[:cut])
            link.driver.feed(raw[cut:] + frame(0x77, 2, 0))
            self.assertEqual((levels(link), link.driver.state["mode"]), ((100, 100, 51), "transparency"))
        link = Link(Galaxy, "Buds2")
        link.driver.feed(raw[:-3] + b"\0\0\xdd" + b"\xfd\x00\x00nonsense" + frame(0x77, 9) + frame(0x61, 1))
        self.assertEqual(levels(link), (None, None, None))

    def test_status_charging(self):
        link = Link(Galaxy, "Galaxy Buds3 (1A2B)")
        link.driver.feed(frame(0x60, 1, 50, 60, 1, 0, 0x33, 70, 0x11))
        self.assertEqual(link.driver.state["battery"]["left"], {"level": 50, "charging": True})
        self.assertFalse(link.driver.state["battery"]["right"]["charging"])
        self.assertTrue(link.driver.state["battery"]["case"]["charging"])

    def test_set_mode_bytes(self):
        # encodeMessage(command, parameter) of Gadgetbridge's GalaxyBudsProtocol
        for name, mode, msg_id, value in (("Buds2", "anc", 0x78, 1), ("Galaxy Buds4 (1)", "adaptive", 0x78, 3),
                                          ("Galaxy Buds Live (1)", "anc", 0x98, 1),
                                          ("Galaxy Buds+ (1)", "transparency", 0x80, 1)):
            link = Link(Galaxy, name)
            link.driver.set_mode(mode)
            self.assertEqual(link.sent, [frame(msg_id, value)])
        link = Link(Galaxy, "Galaxy Buds (1)")
        link.driver.set_mode("off")
        self.assertEqual(link.sent[0][:5], bytes.fromhex("fe00048000"))

    def test_ack_and_unknown_model(self):
        link = Link(Galaxy, "Buds2")
        link.driver.feed(frame(0x42, 0x78, 1))
        self.assertEqual(link.driver.state["mode"], "anc")
        link = Link(Galaxy, "My earbuds")
        self.assertEqual(link.driver.state["modes"], [])
        link.driver.feed(frame(0x77, 0))
        self.assertEqual(link.driver.state["modes"], ["anc", "off", "transparency"])

    def test_names(self):
        for name in ("Galaxy Buds (12AB)", "Galaxy Buds+ (12AB)", "Buds2 Pro", "Galaxy Buds3 FE"):
            self.assertTrue(Galaxy.matches(name, []), name)
        for name in ("Redmi Buds 6", "Galaxy Watch6", "Galaxy S24", "OnePlus Buds 3"):
            self.assertFalse(Galaxy.matches(name, []), name)


if __name__ == "__main__":
    unittest.main()
