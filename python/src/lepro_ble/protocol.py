"""Frame format and crypto of the Lepro Bluetooth bulbs (see docs/PROTOCOL.md).

Frame: [CRC16 BE][5A][flags][seq BE][cmd BE][len BE][payload]. The CRC
(CRC-16/ARC) covers everything after itself. Payloads are AES-128-CBC with
PKCS#7 padding.

With a small MTU the bulb splits a message into fragments, each one a frame
with its own CRC: flags 0x51 (first, with the total payload length in place
of the command), 0x52 (middle), 0x53 (last). `seq` goes up by one each time.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from cryptography.hazmat.primitives import padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

SERVICE_UUID = "1e2aa501-7292-4263-a8f1-be907f039a1f"
WRITE_UUID = "1e2aa502-7292-4263-a8f1-be907f039a1f"
NOTIFY_UUID = "1e2aa503-7292-4263-a8f1-be907f039a1f"

# What the bulb advertises: not its GATT service, but this short UUID.
ADVERTISED_NAME = "LP"
ADVERTISED_SERVICE_UUID = "0000a501-0000-1000-8000-00805f9b34fb"
MANUFACTURER_ID = 0x504C

CMD_SEARCH = 0x1000
CMD_DEVINFO = 0x1001
CMD_BOND = 0x1002
CMD_BOND_REPLY = 0x1003
CMD_UNBOND = 0x1004
CMD_UNBOND_REPLY = 0x1005
CMD_DP_SET = 0x1100
CMD_ACK = 0x1101
CMD_DP_QUERY = 0x1102
CMD_DP_REPORT = 0x1103
CMD_LOG = 0x2000

HEADER_LEN = 10
MAGIC = 0x5A
FLAGS_SINGLE = 0x50
FLAGS_FIRST = 0x51
FLAGS_MIDDLE = 0x52
FLAGS_LAST = 0x53
MAX_PAYLOAD = 1024

_BASE = bytes.fromhex("34aeb43522130ecff4d2525e6c290bf9")
IV_HANDSHAKE = bytes.fromhex("2c7eefe2947e635de09c73bd32edf3e3")
IV_DATA = bytes.fromhex("50e23b111cc0ae8731f5f3e773abc476")

QUERY_PAYLOAD = b'["d1","d2","d3","d4","d5"]\x00'
# Of both bond and unbond.
BOND_PAYLOAD = bytes.fromhex("5a5aa5a500000000")
STATUS_ALREADY_BONDED = 7


def crc16_arc(data: bytes) -> int:
    crc = 0
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = (crc >> 1) ^ 0xA001 if crc & 1 else crc >> 1
    return crc


def static_key(mac: bytes) -> bytes:
    """Handshake key: MAC[3..5] + constant."""
    return mac[3:6] + _BASE[3:]


def session_key(mac: bytes, r: int) -> bytes:
    """Session key: MAC[3..5] + R (u32 big-endian) + constant."""
    return mac[3:6] + r.to_bytes(4, "big") + _BASE[7:]


def encrypt(key: bytes, iv: bytes, data: bytes) -> bytes:
    padder = padding.PKCS7(128).padder()
    padded = padder.update(data) + padder.finalize()
    enc = Cipher(algorithms.AES(key), modes.CBC(iv)).encryptor()
    return enc.update(padded) + enc.finalize()


def decrypt(key: bytes, iv: bytes, data: bytes) -> bytes:
    """Decrypt and unpad. Raises ValueError on a bad size or padding."""
    if not data or len(data) % 16:
        raise ValueError("ciphertext length is not a multiple of 16")
    dec = Cipher(algorithms.AES(key), modes.CBC(iv)).decryptor()
    padded = dec.update(data) + dec.finalize()
    unpadder = padding.PKCS7(128).unpadder()
    return unpadder.update(padded) + unpadder.finalize()


def build_frame(seq: int, cmd: int, payload: bytes, flags: int = FLAGS_SINGLE) -> bytes:
    body = (
        bytes([MAGIC, flags])
        + seq.to_bytes(2, "big")
        + cmd.to_bytes(2, "big")
        + len(payload).to_bytes(2, "big")
        + payload
    )
    return crc16_arc(body).to_bytes(2, "big") + body


@dataclass(frozen=True)
class Frame:
    seq: int
    cmd: int
    payload: bytes
    flags: int = FLAGS_SINGLE


class FrameParser:
    """Reassembles messages from a stream of notification chunks.

    A fragmented message comes out as one Frame, with the `seq` of its first
    fragment. If a fragment is lost or corrupt, the whole message is dropped.
    """

    def __init__(self) -> None:
        self._buf = bytearray()
        # Fragmented message being received.
        self._parts: bytearray | None = None
        self._parts_total = 0
        self._parts_seq = 0
        self._next_seq = 0

    def feed(self, data: bytes) -> list[Frame]:
        self._buf += data
        frames: list[Frame] = []
        while (start := self._next_frame()) is not None:
            buf = self._buf
            end = start + HEADER_LEN + int.from_bytes(buf[start + 8 : start + 10], "big")
            frame = Frame(
                seq=int.from_bytes(buf[start + 4 : start + 6], "big"),
                cmd=int.from_bytes(buf[start + 6 : start + 8], "big"),
                payload=bytes(buf[start + HEADER_LEN : end]),
                flags=buf[start + 3],
            )
            del buf[:end]
            if frame.flags in (FLAGS_FIRST, FLAGS_MIDDLE, FLAGS_LAST):
                joined = self._join(frame)
                if joined is not None:
                    frames.append(joined)
            else:
                frames.append(frame)
        return frames

    def _next_frame(self) -> int | None:
        """Offset of the first complete frame with a good CRC, if any.

        Looks past bad data and past a frame that is still incomplete: its
        length may be damaged, or one of its chunks lost. Bytes that cannot
        start a frame are dropped.
        """
        buf = self._buf
        keep: int | None = None  # start of the first frame still incomplete
        for start in range(len(buf)):
            if len(buf) - start < HEADER_LEN:
                if keep is None:
                    keep = start
                break
            if buf[start + 2] != MAGIC:
                continue
            plen = int.from_bytes(buf[start + 8 : start + 10], "big")
            if plen > MAX_PAYLOAD:
                continue
            end = start + HEADER_LEN + plen
            if end > len(buf):
                if keep is None:
                    keep = start
                continue
            crc = int.from_bytes(buf[start : start + 2], "big")
            if crc16_arc(bytes(buf[start + 2 : end])) == crc:
                return start
        del buf[: len(buf) if keep is None else keep]
        return None

    def _join(self, part: Frame) -> Frame | None:
        """Add a fragment. Returns the message once it is complete."""
        if part.flags == FLAGS_FIRST:
            self._parts = bytearray(part.payload)
            self._parts_total = part.cmd  # total length, in place of the command
            self._parts_seq = part.seq
            self._next_seq = (part.seq + 1) & 0xFFFF
            return None
        if self._parts is None or part.seq != self._next_seq:
            self._parts = None
            return None
        self._parts += part.payload
        self._next_seq = (part.seq + 1) & 0xFFFF
        if len(self._parts) > self._parts_total:
            self._parts = None
            return None
        if part.flags != FLAGS_LAST:
            return None
        payload, self._parts = bytes(self._parts), None
        if len(payload) != self._parts_total:
            return None
        return Frame(seq=self._parts_seq, cmd=part.cmd, payload=payload)


def handshake_plain(mtu: int, r: int, epoch: int) -> bytes:
    """16-byte plaintext of the handshake: four big-endian u32."""
    return b"".join(
        v.to_bytes(4, "big") for v in (0x5A5AA5A5, mtu - 3, r, epoch)
    )


def _clamp(v: int, lo: int, hi: int) -> int:
    return max(lo, min(hi, v))


def power_json(on: bool) -> bytes:
    return b'{"d1":1}\x00' if on else b'{"d1":0}\x00'


def white_json(bright: int, temp: int) -> bytes:
    bright = _clamp(bright, 10, 1000)
    temp = _clamp(temp, 0, 1000)
    return f'{{"d1":1,"d2":0,"d3":{bright},"d4":{temp}}}'.encode() + b"\x00"


def colour_json(hue: int, sat: int, val: int) -> bytes:
    hue = _clamp(hue, 0, 360)
    sat = _clamp(sat, 0, 1000)
    val = _clamp(val, 10, 1000)
    return f'{{"d1":1,"d2":1,"d5":"{hue:04X}{sat:04X}{val:04X}"}}'.encode() + b"\x00"


def parse_mac(text: str) -> bytes:
    parts = text.split(":")
    if len(parts) != 6:
        raise ValueError(f"invalid MAC address: {text!r}")
    try:
        return bytes(int(p, 16) for p in parts)
    except ValueError as err:
        raise ValueError(f"invalid MAC address: {text!r}") from err


def firmware_version(devinfo: bytes) -> str | None:
    """Three bytes near the end of the device information: 02 00 17 -> 2.0.23.

    Three more bytes follow it (01 00 00 on a B1), of unknown meaning.
    """
    if len(devinfo) < 6:
        return None
    return ".".join(str(b) for b in devinfo[-6:-3])


def is_set_up(manufacturer_data: Mapping[int, bytes]) -> bool | None:
    """Whether an advertising bulb is already set up (bonded).

    False: new or reset, blinking blue, to be bonded before use. None: the
    advertisement does not say, or is not one we know.
    """
    data = manufacturer_data.get(MANUFACTURER_ID, b"")
    if len(data) < 9:  # flags, 2 bytes, MAC address
        return None
    return {0x20: False, 0xA0: True}.get(data[0])
