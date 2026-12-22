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
    is_set_up,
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
    assert len(frames) == 1
    assert frames[0].seq == 0x30 and frames[0].cmd == 0x1100


def test_parser_two_in_one():
    assert len(FrameParser().feed(VECTOR + VECTOR)) == 2


def test_parser_resync():
    frames = FrameParser().feed(b"\x00\x01\x02" + VECTOR)
    assert len(frames) == 1


def test_parser_oversize():
    bad = bytes([0, 0, 0x5A, 0x50, 0, 1, 0x11, 0, 0x04, 0x01])
    frames = FrameParser().feed(bad + VECTOR)
    assert len(frames) == 1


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
    # End of the real device information of a B1: the version is not last.
    assert firmware_version(b"\x00" * 65 + bytes.fromhex("01020017010000")) == "2.0.23"
    assert firmware_version(b"\x02\x00\x17") is None


# Real 0x1001 reply of a B1 when the handshake announces an MTU of 23.
FRAGMENTS = [
    bytes.fromhex(h)
    for h in (
        "c5955a5100010050000a4b9436f8336c407f12bb",
        "d4285a5200021001000a0fd36d011edcdd023e44",
        "5d9c5a5200031001000a87b91f762a391fc9420e",
        "3e485a5200041001000ae5596d0c52c408208a05",
        "15d55a5200051001000a96037b05e8d0b191ef5a",
        "c1b85a5200061001000a16b092506193b88cf6e6",
        "5edb5a5200071001000ad02ca2cf1f65d9aba23c",
        "3f5a5a5300081001000a80c24258fec0fa986344",
    )
]


def test_fragments_are_joined():
    parser = FrameParser()
    assert [f for part in FRAGMENTS[:-1] for f in parser.feed(part)] == []
    (frame,) = parser.feed(FRAGMENTS[-1])
    assert (frame.cmd, frame.seq) == (0x1001, 1)
    assert frame.payload == b"".join(part[10:] for part in FRAGMENTS)
    assert len(frame.payload) == 0x50


def test_single_frame_between_fragments():
    stream = b"".join(FRAGMENTS[:3]) + VECTOR + b"".join(FRAGMENTS[3:])
    assert [f.cmd for f in FrameParser().feed(stream)] == [0x1100, 0x1001]


def test_lost_fragment_drops_the_message_only():
    parser = FrameParser()
    assert parser.feed(b"".join(FRAGMENTS[:3] + FRAGMENTS[4:])) == []
    assert [f.cmd for f in parser.feed(b"".join(FRAGMENTS) + VECTOR)] == [0x1001, 0x1100]


def test_corrupt_fragment_drops_the_message():
    bad = bytearray(FRAGMENTS[4])
    bad[-1] ^= 1
    parts = [*FRAGMENTS[:4], bytes(bad), *FRAGMENTS[5:]]
    assert FrameParser().feed(b"".join(parts)) == []


def test_orphan_fragments_are_ignored():
    assert FrameParser().feed(b"".join(FRAGMENTS[1:])) == []


def test_is_set_up():
    # Real advertisements of the same B1, before and after bonding.
    assert is_set_up({0x504C: bytes.fromhex("200201fce8c0116d1600000035")}) is False
    assert is_set_up({0x504C: bytes.fromhex("a00201fce8c0116d1600000035")}) is True


def test_is_set_up_unknown():
    assert is_set_up({}) is None
    assert is_set_up({0x1234: b"\x20" * 13}) is None
    assert is_set_up({0x504C: b""}) is None
    assert is_set_up({0x504C: b"\x20\x02"}) is None
    assert is_set_up({0x504C: b"\x60" + bytes(12)}) is None


@pytest.mark.parametrize("length", [0x0000, 0x003A, 0x020A, 0xFFFF])
def test_corrupt_length_does_not_eat_the_next_frames(length):
    bad = bytearray(VECTOR)
    bad[8:10] = length.to_bytes(2, "big")
    parser = FrameParser()
    assert len([f for part in [bytes(bad)] + [VECTOR] * 5 for f in parser.feed(part)]) == 5


def test_lost_chunk_does_not_eat_the_next_frame():
    parser = FrameParser()
    assert parser.feed(VECTOR[:20]) == []  # its last 6 bytes never come
    assert len(parser.feed(VECTOR)) == 1


def test_byte_by_byte():
    parser = FrameParser()
    stream = b"\x00\x5a" + VECTOR + VECTOR
    assert len([f for b in stream for f in parser.feed(bytes([b]))]) == 2
