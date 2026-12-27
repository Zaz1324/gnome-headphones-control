# SPDX-License-Identifier: AGPL-3.0-or-later
"""Sony driver. Vector sources are Gadgetbridge (GB); "hand" means built from its encoder/parser."""
import unittest

from link import Link
from drivers.sony import ACK, COMMAND_1, Sony, decode, encode

# GB SonyHeadphonesProtocol.decodeResponse comments (real device replies).
INIT_V1 = "01:00:40:10"                  # WH-1000XM3
INIT_V2 = "01:00:03:00:00:07:00:00"      # LinkBuds S 2.0.2


def raw(text):
    return bytes.fromhex(text.replace(":", ""))


def payloads(link):
    """Command payloads the driver sent, ACKs left out."""
    frames = [decode(f[1:-1]) for f in link.sent]
    return [p.hex(":") for kind, _, p in frames if kind == COMMAND_1]


class Device:
    """Plays the headphones: ACKs what was sent and sends commands."""

    def __init__(self, name, init):
        self.link = Link(Sony, name)
        self.driver = self.link.driver
        self.driver.start()
        self.seq = 0
        self.ack()
        self.say(init)
        while self.driver.queue:
            self.ack()
        self.ack()

    def ack(self):
        self.driver.feed(encode(ACK, 1 - self.driver.seq))

    def say(self, text):
        self.seq ^= 1
        self.driver.feed(encode(COMMAND_1, self.seq, raw(text)))


class SonyTest(unittest.TestCase):
    def test_framing_matches_source_vectors(self):
        # GB SonyProtocolImplV2Test: getAudioCodec, getAmbientSoundControlButtonMode
        self.assertEqual(encode(COMMAND_1, 1, raw("12:02")), raw("3e:0c:01:00:00:00:02:12:02:23:3c"))
        self.assertEqual(encode(COMMAND_1, 0, raw("fa:03")), raw("3e:0c:00:00:00:00:02:fa:03:0b:3c"))

    def test_escaping_round_trip(self):          # hand
        frame = encode(COMMAND_1, 0, b"\x3c\x3d\x3e")
        self.assertIn(raw("3d:2c:3d:2d:3d:2e"), frame)
        self.assertEqual(decode(frame[1:-1])[2], b"\x3c\x3d\x3e")

    def test_handshake_acks_and_queue(self):
        link = Link(Sony, "WH-1000XM3")
        link.driver.start()
        self.assertEqual(link.sent, [raw("3e:0c:00:00:00:00:02:00:00:0e:3c")])   # hand
        link.driver.feed(encode(ACK, 1))
        self.assertEqual(len(link.sent), 1)
        link.driver.feed(encode(COMMAND_1, 1, raw(INIT_V1)))
        self.assertEqual(link.sent[1], encode(ACK, 0))
        # one request at a time, with the sequence number the last ACK gave
        self.assertEqual(link.sent[2], encode(COMMAND_1, 1, raw("10:00")))       # GB V1 test getBattery
        self.assertEqual(len(link.sent), 3)
        link.driver.feed(encode(ACK, 1))       # repeated number: ignored
        self.assertEqual(len(link.sent), 3)
        link.driver.feed(encode(ACK, 0))
        self.assertEqual(link.sent[3], encode(COMMAND_1, 0, raw("66:02")))       # GB V1 test get

    def test_init_retry(self):
        link = Link(Sony, "WH-1000XM3")
        link.driver.start()
        for _ in range(4):
            if link.timers:
                link.timers.pop(0)[1]()
        self.assertEqual(len(link.sent), 3)
        self.assertEqual(len(set(link.sent)), 1)

    def test_queries_per_model(self):
        # request bytes: GB V2 test getBattery, V2 getAmbientSoundControl
        for name, sent in (("WF-1000XM4", ["22:09", "22:0a", "66:17"]),
                           ("LinkBuds S", ["22:09", "22:0a", "66:15"]),
                           ("WF-C700N", ["22:01", "22:0a", "66:17"]),
                           ("LinkBuds", ["22:09", "22:0a"]),
                           ("WH-1000XM5", ["22:00", "66:15"])):
            self.assertEqual(payloads(Device(name, INIT_V2).link)[1:], sent, name)

    def test_battery(self):                      # hand
        device = Device("WH-1000XM3", INIT_V1)
        device.say("11:00:50:01")
        self.assertEqual(device.driver.state["battery"]["single"], {"level": 80, "charging": True})
        self.assertEqual(device.link.sent[-1], encode(ACK, 1 - device.seq))

        device = Device("WF-1000XM5", INIT_V2)
        device.say("23:09:5a:00:00:00")          # right earbud away
        device.say("25:0a:32:01")
        battery = device.driver.state["battery"]
        self.assertEqual(battery["left"], {"level": 90, "charging": False})
        self.assertIsNone(battery["right"])
        self.assertEqual(battery["case"], {"level": 50, "charging": True})

    def test_v1_mode_read_and_set(self):
        device = Device("WH-1000XM3", INIT_V1)
        device.say("67:02:01:02:00:01:01:0a")    # hand: ambient, focus on voice, level 10
        self.assertEqual(device.driver.state["mode"], "transparency")
        self.assertEqual(device.driver.state["modes"], ["anc", "off", "transparency"])
        device.say("69:02:01:02:02:01:00:00")    # hand: the button switched to anc
        self.assertEqual(device.driver.state["mode"], "anc")
        # expected bytes: GB V1 test setAmbientSoundControl, wind noise table
        for mode, expected in (("anc", "68:02:11:02:02:01:01:00"),
                               ("off", "68:02:00:02:00:01:01:0a"),
                               ("transparency", "68:02:11:02:00:01:01:0a")):
            device.driver.set_mode(mode)
            self.assertEqual(payloads(device.link)[-1], expected)
            device.ack()

    def test_v1_without_wind_reduction(self):
        device = Device("Sony mystery", INIT_V1)
        self.assertEqual(device.driver.state["modes"], [])
        device.say("67:02:01:00:00:01:00:0f")    # hand
        # GB V1 test setAmbientSoundControl
        for mode, expected in (("anc", "68:02:11:00:01:01:00:00"), ("off", "68:02:00:00:00:01:00:0f")):
            device.driver.set_mode(mode)
            self.assertEqual(payloads(device.link)[-1], expected)

    def test_v2_modes(self):                     # hand, from the V2 encoder
        device = Device("WF-1000XM4", INIT_V2)
        device.say("67:17:01:01:01:02:00:14")
        self.assertEqual(device.driver.state["mode"], "transparency")
        device.say("69:17:01:01:00:03:00:14")    # wind noise reduction
        self.assertEqual(device.driver.state["mode"], "anc")
        for mode, expected in (("anc", "68:17:01:01:00:02:00:14"), ("off", "68:17:01:00:00:02:00:14"),
                               ("transparency", "68:17:01:01:01:02:00:14")):
            device.driver.set_mode(mode)
            self.assertEqual(payloads(device.link)[-1], expected)

        device = Device("WH-1000XM5", INIT_V2)
        device.say("67:15:01:01:00:01:07")
        self.assertEqual(device.driver.state["mode"], "anc")
        device.driver.set_mode("transparency")
        self.assertEqual(payloads(device.link)[-1], "68:15:01:01:01:01:07")
        device.link.timers[-1][1]()
        self.assertEqual(payloads(device.link)[-1], "66:15")

    def test_model_without_noise_cancelling(self):   # hand
        device = Device("WF-C510", INIT_V2)
        device.say("67:22:01:01:00:00:05")
        self.assertEqual((device.driver.state["mode"], device.driver.state["modes"]),
                         ("transparency", ["off", "transparency"]))

    def test_split_glued_and_garbage(self):
        frame = encode(COMMAND_1, 1, raw("67:02:01:00:01:01:00:00"))     # hand
        for cut in range(len(frame)):
            device = Device("WH-1000XM3", INIT_V1)
            device.driver.feed(frame[:cut])
            device.driver.feed(frame[cut:])
            self.assertEqual(device.driver.state["mode"], "anc")
        device = Device("WH-1000XM3", INIT_V1)
        sent = len(device.link.sent)
        for junk in (b"\x3c\x3e\x3c", b"\x00\xff\x3e\x3d\x3c", raw("3e:0c:00:00:00:00:02:67:02:00:3c"),
                     encode(COMMAND_1, 0, b"")):
            device.driver.feed(junk)
        self.assertEqual(len(device.link.sent), sent)
        device.driver.feed(b"\x3e\x0c\x00" + frame + frame)
        self.assertEqual(device.driver.state["mode"], "anc")
        for bad in ("67", "67:02", "11", "11:01:05", "67:02:01:07:00:01:00:00"):
            device.say(bad)

    def test_names(self):
        for name in ("WH-1000XM4", "LE_WH", "LinkBuds", "ULT WEAR", "WF-C710N"):
            self.assertEqual(Sony.matches(name, []), name != "LE_WH", name)
        for name in ("LE_WF-C710N", "Redmi Buds 6", "Bose QC 35 II", "Galaxy Buds"):
            self.assertFalse(Sony.matches(name, []), name)


if __name__ == "__main__":
    unittest.main()
