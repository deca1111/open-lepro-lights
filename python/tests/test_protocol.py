import pytest

from lepro_ble.models import LeproState, parse_report
from lepro_ble.protocol import (
    IV_DATA,
    QUERY_PAYLOAD,
    FrameParser,
    build_frame,
    colour_json,
    decrypt,
    encrypt,
    firmware_version,
    handshake_plain,
    parse_mac,
    power_json,
    session_key,
    white_json,
)

MAC = "fc:e8:c0:11:6d:16"
VECTOR = bytes.fromhex("2bdb5a50003011000010" "17c9c37ce60b78bf3176c95018f8b299")


def vector_frame() -> bytes:
    key = session_key(parse_mac(MAC), 0x6B8B4567)
    return build_frame(0x30, 0x1100, encrypt(key, IV_DATA, b'{"d1":0}\x00'))


def test_vector():
    assert vector_frame() == VECTOR


def test_roundtrip():
    k = session_key(parse_mac(MAC), 1)
    assert decrypt(k, IV_DATA, encrypt(k, IV_DATA, b"x" * 17)) == b"x" * 17


def test_bad_padding_raises():
    k = session_key(parse_mac(MAC), 1)
    with pytest.raises(ValueError):
        decrypt(k, IV_DATA, b"\x00" * 16)


def test_parser_split():
    p = FrameParser()
    assert p.feed(VECTOR[:7]) == []
    frames = p.feed(VECTOR[7:])
    assert len(frames) == 1 and frames[0].crc_ok
    assert frames[0].seq == 0x30 and frames[0].cmd == 0x1100


def test_parser_two_in_one():
    assert len(FrameParser().feed(VECTOR + VECTOR)) == 2


def test_parser_resync():
    frames = FrameParser().feed(b"\x00\x01\x02" + VECTOR)
    assert len(frames) == 1 and frames[0].crc_ok


def test_parser_oversize():
    bad = bytes([0, 0, 0x5A, 0x50, 0, 1, 0x11, 0, 0x04, 0x01])
    frames = FrameParser().feed(bad + VECTOR)
    assert len(frames) == 1 and frames[0].crc_ok


def test_json_builders():
    assert power_json(True) == b'{"d1":1}\x00'
    assert white_json(300, 0) == b'{"d1":1,"d2":0,"d3":300,"d4":0}\x00'
    assert colour_json(225, 1000, 800) == b'{"d1":1,"d2":1,"d5":"00E103E80320"}\x00'


def test_json_builders_clamp():
    assert white_json(0, 2000) == b'{"d1":1,"d2":0,"d3":10,"d4":1000}\x00'
    assert colour_json(400, 1000, 800) == b'{"d1":1,"d2":1,"d5":"016803E80320"}\x00'


def test_query_payload():
    assert QUERY_PAYLOAD == b'["d1","d2","d3","d4","d5"]\x00'


def test_handshake_plain():
    assert handshake_plain(247, 0x6B8B4567, 0x01020304) == bytes.fromhex(
        "5a5aa5a5" "000000f4" "6b8b4567" "01020304"
    )


def test_parse_report():
    s = parse_report(b'{"d1":true,"d2":1,"d5":"00780064012C"}\x00', LeproState(bright=42))
    assert (s.on, s.colour, s.hue, s.sat, s.val) == (True, True, 120, 100, 300)
    assert s.bright == 42 and s.temp == 500


def test_firmware_version():
    assert firmware_version(b"\x00" * 77 + b"\x02\x00\x17") == "2.0.23"
