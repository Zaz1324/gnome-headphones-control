# SPDX-License-Identifier: AGPL-3.0-or-later
"""Redmi Buds wire protocol: framing, handshake, message payloads.

Ported from Gadgetbridge (service/devices/redmibuds, AGPL-3.0) and
0xKahli/redmi-buds-pc (AGPL-3.0). Pure functions, no I/O.
"""

HEADER = b"\xfe\xdc\xba"
TRAILER = 0xEF

REQUEST = 0xC4
RESPONSE = 0x04

OP_DEVICE_INFO = 0x02
OP_VENDOR_SET = 0x08
OP_RUN_INFO = 0x09
OP_REPORT_STATUS = 0x0E
OP_AUTH_CHALLENGE = 0x50
OP_AUTH_CONFIRM = 0x51
OP_SET_CONFIG = 0xF2
OP_GET_CONFIG = 0xF3
OP_NOTIFY_CONFIG = 0xF4

CFG_GESTURES = 0x02
CFG_NOISE_CYCLE = 0x0A
CFG_NOISE = 0x0B

MODES = {0: "off", 1: "anc", 2: "transparency"}
MODE_CODES = {name: code for code, name in MODES.items()}
TAPS = {4: "single", 1: "double", 2: "triple", 3: "long"}
TAP_CODES = {name: code for code, name in TAPS.items()}


def encode(msg_type, opcode, seq, payload=b""):
    head = bytes([seq]) if msg_type & 0x40 else bytes([0, seq])
    body = head + bytes(payload)
    return HEADER + bytes([msg_type, opcode]) + len(body).to_bytes(2, "big") + body + bytes([TRAILER])


class FrameBuffer:
    """Reassembles (type, opcode, seq, payload) messages from a byte stream."""

    def __init__(self):
        self._buf = bytearray()

    def feed(self, data):
        self._buf += data
        messages = []
        while True:
            start = self._buf.find(HEADER)
            if start < 0:
                del self._buf[:-2]
                return messages
            del self._buf[:start]
            if len(self._buf) < 7:
                return messages
            size = 7 + int.from_bytes(self._buf[5:7], "big") + 1
            if len(self._buf) < size:
                return messages
            if self._buf[size - 1] != TRAILER:
                del self._buf[:3]  # false header: resynchronise on the next one
                continue
            frame = bytes(self._buf[:size])
            del self._buf[:size]
            offset = 8 if frame[3] & 0x40 else 9
            if size > offset:
                messages.append((frame[3], frame[4], frame[offset - 1], frame[offset:-1]))


def tlvs(payload):
    """Yield (type, data) from a [len][type][data...] list."""
    i = 0
    while i + 1 < len(payload):
        end = i + 1 + payload[i]
        if payload[i] >= 1:
            yield payload[i + 1], payload[i + 2:end]
        i = end


def configs(payload):
    """Yield (config id, value) from a [len][id be16][value...] list."""
    i = 0
    while i + 2 < len(payload):
        end = i + 1 + payload[i]
        if payload[i] >= 2:
            yield int.from_bytes(payload[i + 1:i + 3], "big"), payload[i + 3:end]
        i = end


def battery(byte):
    """0xFF: that part is out of reach right now. Bit 7: charging."""
    if byte == 0xFF or byte & 0x7F > 100:
        return None
    return {"level": byte & 0x7F, "charging": bool(byte & 0x80)}


def batteries(data):
    return {part: battery(b) for part, b in zip(("left", "right", "case"), data)}


def gestures(value):
    table = {}
    for i in range(0, len(value) - 2, 3):
        name = TAPS.get(value[i])
        if name:
            table[name] = [value[i + 1], value[i + 2]]
    return table


def config_payload(config, value):
    value = bytes(value)
    return bytes([len(value) + 2]) + config.to_bytes(2, "big") + value


# -- handshake (a SAFER+ variant with a fixed plaintext) ----------------------

_PLAINTEXT = bytes.fromhex("11223333221111223333221111223333")
_XOR = [bool(0x9999 >> i & 1) for i in range(16)]
_COEFF = [
    [2, 1, 1, 1, 4, 2, 1, 1, 2, 2, 4, 2, 4, 4, 16, 8],
    [2, 1, 1, 1, 4, 2, 1, 1, 1, 1, 2, 1, 2, 2, 8, 4],
    [1, 1, 4, 2, 2, 2, 4, 2, 16, 8, 4, 4, 2, 1, 1, 1],
    [1, 1, 4, 2, 1, 1, 2, 1, 8, 4, 2, 2, 2, 1, 1, 1],
    [16, 8, 2, 2, 4, 2, 4, 4, 1, 1, 4, 2, 1, 1, 2, 1],
    [8, 4, 1, 1, 2, 1, 2, 2, 1, 1, 4, 2, 1, 1, 2, 1],
    [2, 2, 4, 2, 4, 4, 16, 8, 2, 1, 1, 1, 4, 2, 1, 1],
    [1, 1, 2, 1, 2, 2, 8, 4, 2, 1, 1, 1, 4, 2, 1, 1],
    [4, 2, 4, 4, 16, 8, 2, 2, 1, 1, 2, 1, 1, 1, 4, 2],
    [2, 1, 2, 2, 8, 4, 1, 1, 1, 1, 2, 1, 1, 1, 4, 2],
    [4, 4, 16, 8, 1, 1, 2, 1, 4, 2, 1, 1, 4, 2, 2, 2],
    [2, 2, 8, 4, 1, 1, 2, 1, 4, 2, 1, 1, 2, 1, 1, 1],
    [1, 1, 2, 1, 1, 1, 4, 2, 4, 4, 16, 8, 2, 2, 4, 2],
    [1, 1, 2, 1, 1, 1, 4, 2, 2, 2, 8, 4, 1, 1, 2, 1],
    [4, 2, 1, 1, 2, 1, 1, 1, 4, 2, 2, 2, 16, 8, 4, 4],
    [4, 2, 1, 1, 2, 1, 1, 1, 2, 1, 1, 1, 8, 4, 2, 2],
]
_EXP = [pow(45, i, 257) & 0xFF for i in range(256)]
_LOG = [0] * 256
for _i, _v in enumerate(_EXP):
    _LOG[_v] = _i


def challenge_response(challenge):
    key = bytearray(challenge)
    key[15] ^= 6
    checksum = 0
    for b in key:
        checksum ^= b
    register = list(key) + [checksum]
    keys = [list(key)]
    for n in range(1, 17):
        register = [(b << 3 | b >> 5) & 0xFF for b in register]
        bias = [pow(45, pow(45, 17 * (n + 1) + i + 1, 257), 257) & 0xFF for i in range(16)]
        keys.append([(register[(n + i) % 17] + bias[i]) & 0xFF for i in range(16)])

    def mix(block, k, xor_first):
        return [b ^ x if xor == xor_first else (b + x) & 0xFF for b, x, xor in zip(block, k, _XOR)]

    block = list(_PLAINTEXT)
    for n in range(8):
        if n == 2:
            block = mix(block, _PLAINTEXT, True)
        block = mix(block, keys[2 * n], True)
        block = [_EXP[b] if xor else _LOG[b] for b, xor in zip(block, _XOR)]
        block = mix(block, keys[2 * n + 1], False)
        block = [sum(c * b for c, b in zip(row, block)) & 0xFF for row in _COEFF]
    return bytes(mix(block, keys[16], True))
