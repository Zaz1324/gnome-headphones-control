import unittest
from link import Link
from drivers import redmi as p


class Protocol(unittest.TestCase):
    def test_handshake_vector_from_real_6_lite(self):
        self.assertEqual(p.challenge_response(bytes.fromhex("778dff24db832389971c7b34b06eb512")).hex(),
                         "c951960d40be3e53dee31d7a7d25947c")

    def test_frames_survive_splits_and_noise(self):
        raw = b"\x00\xfe" + p.encode(p.REQUEST, 2, 5, b"\xff" * 4) + p.encode(p.RESPONSE, 0x50, 0, b"\x01")
        for cut in range(len(raw)):
            fb = p.FrameBuffer()
            got = fb.feed(raw[:cut]) + fb.feed(raw[cut:])
            self.assertEqual(got, [(0xC4, 2, 5, b"\xff" * 4), (4, 0x50, 0, b"\x01")])

    def test_false_header_does_not_swallow_next_frame(self):
        good = p.encode(p.REQUEST, 2, 1, b"\x01")
        self.assertEqual(len(p.FrameBuffer().feed(p.HEADER + b"\xc4\x02\x00\x02\x00\x00\x00" + good)), 1)

    def test_battery(self):
        self.assertEqual(p.batteries(b"\x5a\xe4\xff"), {
            "left": {"level": 90, "charging": False}, "right": {"level": 100, "charging": True}, "case": None})

    def test_gestures_and_configs(self):
        value = bytes.fromhex("040808010101020303030606")
        self.assertEqual(dict(p.configs(p.config_payload(2, value))), {2: value})
        self.assertEqual(p.gestures(value), {"single": [8, 8], "double": [1, 1], "triple": [3, 3], "long": [6, 6]})

    def test_malformed_lists_terminate(self):
        for junk in (b"", b"\x00", b"\x00\x00\x00", b"\xff\x01", b"\x01\x01\x01"):
            list(p.tlvs(junk)); list(p.configs(junk))

    def test_session_with_recorded_answers(self):
        link = Link(p.Redmi, "Redmi Buds 6 Lite")
        link.driver.start()
        answer = p.challenge_response(link.driver.challenge)
        link.driver.feed(p.encode(p.RESPONSE, 0x50, 0, b"\x01" + answer))
        link.driver.feed(p.encode(0xC0, 0x51, 3, b"\x01\x00"))
        link.driver.feed(p.encode(p.RESPONSE, 0x02, 2, bytes.fromhex("0407575cff")))
        link.driver.feed(p.encode(p.RESPONSE, 0x09, 3, bytes.fromhex("020902")))
        link.driver.feed(p.encode(p.RESPONSE, 0xF3, 4, bytes.fromhex("0e0002040808010203020308030606")))
        state = link.driver.state
        self.assertEqual(state["battery"]["left"], {"level": 87, "charging": False})
        self.assertIsNone(state["battery"]["case"])
        self.assertEqual((state["mode"], state["gestures"]["double"]), ("transparency", [2, 3]))
        link.sent.clear()
        link.driver.set_mode("anc")
        self.assertIn(bytes.fromhex("020401"), link.sent[0])


if __name__ == "__main__":
    unittest.main()
