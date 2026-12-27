import unittest

from link import Link
from drivers.airpods import AirPods, HANDSHAKE, REQUEST_NOTIFICATIONS, SET_FEATURES

# LibrePods docs/AAP Definitions.md, "Example packet from AirPods Pro 2" (recording)
BATTERY = bytes.fromhex("04000400040003020164020104016301010801110201")
# same file, "Metadata" example packet (recording), cut after the manufacturer
METADATA = bytes.fromhex("040004001d0002d5000400416972506f64732050726f004133303438004170706c6520496e632e00")


def noise(code):
    return bytes.fromhex("0400040009000d") + bytes([code, 0, 0, 0])      # AAP Definitions, "Noise Control"


def metadata(model):        # hand-made from the same layout
    return METADATA[:11] + b"x\0" + model + b"\0Apple Inc.\0"


class AirPodsTest(unittest.TestCase):
    def test_handshake(self):
        link = Link(AirPods)
        link.driver.start()
        link.driver.feed(bytes.fromhex("01000400000001000200"))         # ack prefix from airpods_packets.h
        link.driver.feed(bytes.fromhex("040004002b00"))
        self.assertEqual(link.sent, [HANDSHAKE, SET_FEATURES, REQUEST_NOTIFICATIONS])
        link.timers[0][1]()
        self.assertEqual(link.sent[-1], REQUEST_NOTIFICATIONS)

    def test_battery(self):
        link = Link(AirPods)
        link.driver.feed(BATTERY)
        battery = link.driver.state["battery"]
        self.assertEqual(battery["right"], {"level": 100, "charging": False})
        self.assertEqual(battery["left"], {"level": 99, "charging": True})
        self.assertEqual(battery["case"], {"level": 17, "charging": False})
        link.driver.feed(bytes.fromhex("040004000400010801000401"))    # case out of reach
        self.assertIsNone(link.driver.state["battery"]["case"])
        self.assertEqual(link.driver.state["battery"]["left"]["level"], 99)

    def test_modes(self):
        link = Link(AirPods)
        link.driver.feed(METADATA)      # A3048
        self.assertEqual(link.driver.state["modes"], ["anc", "adaptive", "off", "transparency"])
        link.driver.feed(noise(3))
        self.assertEqual(link.driver.state["mode"], "transparency")
        link.driver.set_mode("anc")
        self.assertEqual(link.sent[-1], bytes.fromhex("0400040009000d02000000"))

    def test_models_without_noise_control(self):
        for model in (b"A2032", b"A2565", b"A3053"):
            link = Link(AirPods)
            link.driver.feed(noise(1))
            link.driver.feed(metadata(model))
            link.driver.feed(noise(1))
            self.assertEqual((link.driver.state["modes"], link.driver.state["mode"]), ([], None))

    def test_unknown_model_waits_for_a_report(self):
        link = Link(AirPods)
        link.driver.feed(metadata(b"A9999"))
        self.assertEqual(link.driver.state["modes"], [])
        link.driver.feed(noise(2))
        self.assertEqual(link.driver.state["modes"], ["anc", "off", "transparency"])

    def test_garbage(self):
        link = Link(AirPods)
        for data in (b"", b"\x04", BATTERY[:12], METADATA[:9], noise(9), bytes(30), BATTERY[:6] + b"\x09"):
            link.driver.feed(data)
        self.assertFalse(link.driver.ready)
        self.assertEqual(link.sent, [])

    def test_matching(self):
        self.assertTrue(AirPods.matches("Deniz's AirPods Pro", []))
        self.assertTrue(AirPods.matches("Renamed", ["74ec2172-0bad-4d01-8f77-997b2be0722a"]))
        self.assertFalse(AirPods.matches("Beats Pill", []))


if __name__ == "__main__":
    unittest.main()
