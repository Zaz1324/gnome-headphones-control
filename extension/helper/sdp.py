# SPDX-License-Identifier: AGPL-3.0-or-later
"""Minimal SDP client: which RFCOMM channel carries a given service?"""
import socket
import uuid

BASE = "-0000-1000-8000-00805f9b34fb"


def full(value):
    """Normalise '1101' / 'fd2d' / a full UUID to its lower-case 128-bit form."""
    value = str(value).lower()
    return value if len(value) == 36 else value.zfill(8) + BASE


def _element(data, i):
    """Parse one data element; returns (value, next index)."""
    kind, size = data[i] >> 3, data[i] & 7
    i += 1
    if kind == 0:
        return None, i
    if size < 5:
        length = 1 << size
    else:
        width = 1 << (size - 5)
        length = int.from_bytes(data[i:i + width], "big")
        i += width
    raw, end = data[i:i + length], i + length
    if len(raw) < length:
        raise ValueError("truncated SDP element")
    if kind in (1, 2):
        return int.from_bytes(raw, "big"), end
    if kind == 3:
        return full(raw.hex()) if length < 16 else str(uuid.UUID(bytes=raw)), end
    if kind in (6, 7):
        items, at = [], 0
        while at < length:
            item, at = _element(raw, at)
            items.append(item)
        return items, end
    return bytes(raw), end


def channel_in(attribute_lists, service):
    """RFCOMM channel of the record whose own class list names the service."""
    records, _ = _element(attribute_lists, 0)
    service, rfcomm = full(service), full("0003")
    for record in records:
        attributes = dict(zip(record[::2], record[1::2]))
        if service not in attributes.get(0x0001, []):
            continue
        for protocol in attributes.get(0x0004, []):
            if isinstance(protocol, list) and len(protocol) > 1 and protocol[0] == rfcomm:
                return protocol[1] if protocol[1] in range(1, 31) else None
    return None


def find_channel(mac, service, timeout=5):
    pattern = b"\x35\x11\x1c" + uuid.UUID(full(service)).bytes
    query = pattern + b"\x02\x00" + b"\x35\x06\x09\x00\x01\x09\x00\x04"
    collected, continuation = b"", b"\x00"
    with socket.socket(socket.AF_BLUETOOTH, socket.SOCK_SEQPACKET, socket.BTPROTO_L2CAP) as s:
        s.settimeout(timeout)
        s.connect((mac, 1))
        for _ in range(32):
            body = query + continuation
            s.send(b"\x06\x00\x01" + len(body).to_bytes(2, "big") + body)
            reply = s.recv(4096)
            if len(reply) < 7 or reply[0] != 0x07:
                return None
            count = int.from_bytes(reply[5:7], "big")
            collected += reply[7:7 + count]
            continuation = reply[7 + count:]
            if continuation[:1] in (b"", b"\x00"):
                break
    try:
        return channel_in(collected, service)
    except (IndexError, ValueError, TypeError, RecursionError):
        return None
