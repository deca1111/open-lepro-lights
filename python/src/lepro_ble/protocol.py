"""Frame format and crypto of the Lepro Bluetooth bulbs (see docs/PROTOCOL.md).

Frame: [CRC16 BE][5A][flags][seq BE][cmd BE][len BE][payload]. The CRC
(CRC-16/ARC) covers everything after itself. Payloads are AES-128-CBC with
PKCS#7 padding.
"""

from __future__ import annotations

from dataclasses import dataclass

from cryptography.hazmat.primitives import padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

SERVICE_UUID = "1e2aa501-7292-4263-a8f1-be907f039a1f"
WRITE_UUID = "1e2aa502-7292-4263-a8f1-be907f039a1f"
NOTIFY_UUID = "1e2aa503-7292-4263-a8f1-be907f039a1f"

CMD_SEARCH = 0x1000
CMD_DEVINFO = 0x1001
CMD_DEVINFO_ALT = 0x1005
CMD_DP_SET = 0x1100
CMD_ACK = 0x1101
CMD_DP_QUERY = 0x1102
CMD_DP_REPORT = 0x1103
CMD_LOG = 0x2000

HEADER_LEN = 10
MAGIC = 0x5A
FLAGS_SINGLE = 0x50
MAX_PAYLOAD = 1024

_BASE = bytes.fromhex("34aeb43522130ecff4d2525e6c290bf9")
IV_HANDSHAKE = bytes.fromhex("2c7eefe2947e635de09c73bd32edf3e3")
IV_DATA = bytes.fromhex("50e23b111cc0ae8731f5f3e773abc476")

QUERY_PAYLOAD = b'["d1","d2","d3","d4","d5"]\x00'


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
    crc_ok: bool
    flags: int = FLAGS_SINGLE  # 0x50 = single frame; other values are undocumented


class FrameParser:
    """Reassembles frames from a stream of notification chunks."""

    def __init__(self) -> None:
        self._buf = bytearray()

    def feed(self, data: bytes) -> list[Frame]:
        self._buf += data
        frames: list[Frame] = []
        buf = self._buf
        while len(buf) >= HEADER_LEN:
            if buf[2] != MAGIC:
                del buf[0]
                continue
            plen = int.from_bytes(buf[8:10], "big")
            if plen > MAX_PAYLOAD:
                del buf[0]
                continue
            total = HEADER_LEN + plen
            if len(buf) < total:
                break
            crc_ok = crc16_arc(bytes(buf[2:total])) == int.from_bytes(buf[0:2], "big")
            frames.append(
                Frame(
                    seq=int.from_bytes(buf[4:6], "big"),
                    cmd=int.from_bytes(buf[6:8], "big"),
                    payload=bytes(buf[HEADER_LEN:total]),
                    crc_ok=crc_ok,
                    flags=buf[3],
                )
            )
            del buf[:total]
        return frames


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


def firmware_version(devinfo: bytes) -> str:
    """Last three bytes of the device information, e.g. 02 00 17 -> 2.0.23."""
    return ".".join(str(b) for b in devinfo[-3:])
