"""Tests of LeproDevice against a fake BleakClient that answers like the bulb."""

from __future__ import annotations

import asyncio

import pytest
from bleak.backends.device import BLEDevice
from bleak.exc import BleakError

import lepro_ble.device as device_mod
from lepro_ble import (
    LeproCommandError,
    LeproConnectionError,
    LeproDevice,
    LeproState,
)
from lepro_ble.protocol import (
    CMD_ACK,
    CMD_DEVINFO,
    CMD_DP_QUERY,
    CMD_DP_REPORT,
    CMD_DP_SET,
    CMD_LOG,
    CMD_SEARCH,
    IV_DATA,
    IV_HANDSHAKE,
    NOTIFY_UUID,
    QUERY_PAYLOAD,
    WRITE_UUID,
    FrameParser,
    build_frame,
    decrypt,
    encrypt,
    parse_mac,
    session_key,
    static_key,
)

MAC = "FC:E8:C0:11:6D:16"
FORBIDDEN = (0x1002, 0x1004)  # bond, unbind
DEVINFO = bytes(77) + b"\x02\x00\x17"
REPORT = b'{"d1":true,"d2":1,"d3":300,"d4":200,"d5":"00780064012C"}\x00'

# Real values, read before the fixtures shorten them.
DEFAULT_TIMEOUTS = (
    device_mod.HANDSHAKE_TIMEOUT,
    device_mod.REPLY_TIMEOUT,
    device_mod.IDENTIFY_INTERVAL,
)

# Every command any fake bulb received, in every test.
ALL_CMDS: list[int] = []


class FakeBulb:
    """Fake BleakClient: decrypts what it receives and answers like the bulb."""

    def __init__(self, disconnected_callback) -> None:
        self._mac = parse_mac(MAC)
        self._disconnected_callback = disconnected_callback
        self.is_connected = True
        self.mtu_size = 247
        self.notify_cb = None
        self.received: list[tuple[int, int, bytes]] = []  # (seq, cmd, plaintext)
        self.r: int | None = None
        self.key: bytes | None = None
        self.seq = 0x100
        # Behaviour knobs.
        self.reply_handshake = True
        self.ack_status = 0
        self.nack_sets: set[int] = set()  # indexes of 0x1100 frames to reject
        self.ack_delay = 0.0
        self.reply_ack = True
        self.fail_writes = False
        self.reports: list[bytes] = [REPORT]

    async def start_notify(self, uuid, callback) -> None:
        assert uuid == NOTIFY_UUID
        self.notify_cb = callback

    async def write_gatt_char(self, uuid, data, response=False) -> None:
        assert uuid == WRITE_UUID
        assert response is True
        if not self.is_connected or self.fail_writes:
            raise BleakError("write failed")
        frames = FrameParser().feed(bytes(data))
        assert len(frames) == 1 and frames[0].crc_ok
        f = frames[0]
        ALL_CMDS.append(f.cmd)
        assert f.cmd not in FORBIDDEN, f"forbidden command 0x{f.cmd:04x}"
        if f.cmd == CMD_SEARCH:
            plain = decrypt(static_key(self._mac), IV_HANDSHAKE, f.payload)
            assert plain[:4] == bytes.fromhex("5a5aa5a5")
            assert int.from_bytes(plain[4:8], "big") == self.mtu_size - 3
            self.r = int.from_bytes(plain[8:12], "big")
            self.key = session_key(self._mac, self.r)
            self.received.append((f.seq, f.cmd, plain))
            if self.reply_handshake:
                self._notify(CMD_LOG, b"some internal log\x00")
                self._notify(CMD_DEVINFO, DEVINFO)
            return
        plain = decrypt(self.key, IV_DATA, f.payload)
        self.received.append((f.seq, f.cmd, plain))
        if f.cmd == CMD_DP_SET and self.reply_ack:
            index = len(self.sent(CMD_DP_SET)) - 1
            code = 3 if index in self.nack_sets else self.ack_status
            status = code.to_bytes(4, "big")
            if self.ack_delay:
                asyncio.get_running_loop().call_later(
                    self.ack_delay, self._notify, CMD_ACK, status
                )
            else:
                self._notify(CMD_ACK, status)
        elif f.cmd == CMD_DP_QUERY:
            assert plain == QUERY_PAYLOAD
            for report in self.reports:
                self._notify(CMD_DP_REPORT, report)

    def _notify(self, cmd: int, plain: bytes) -> None:
        """Deliver an encrypted frame later, split in 20-byte notifications."""
        if not self.is_connected:
            return
        self.seq += 1
        frame = build_frame(self.seq, cmd, encrypt(self.key, IV_DATA, plain))
        loop = asyncio.get_running_loop()
        for i in range(0, len(frame), 20):
            loop.call_soon(self.notify_cb, None, bytearray(frame[i : i + 20]))

    async def disconnect(self) -> bool:
        if self.is_connected:
            self.is_connected = False
            if self._disconnected_callback:
                self._disconnected_callback(self)
        return True

    def drop(self) -> None:
        """The bulb drops the link."""
        self.is_connected = False
        if self._disconnected_callback:
            self._disconnected_callback(self)

    def sent(self, cmd: int) -> list[tuple[int, int, bytes]]:
        return [r for r in self.received if r[1] == cmd]


class FakeConnector:
    """Stands in for bleak_retry_connector.establish_connection."""

    def __init__(self) -> None:
        self.calls: list[tuple] = []
        self.clients: list[FakeBulb] = []
        self.fail: Exception | None = None
        self.setup = None  # called with each new FakeBulb

    async def __call__(self, client_class, ble_device, name, **kwargs):
        self.calls.append((client_class, ble_device, name, kwargs))
        if self.fail is not None:
            raise self.fail
        client = FakeBulb(kwargs.get("disconnected_callback"))
        if self.setup:
            self.setup(client)
        self.clients.append(client)
        return client

    @property
    def client(self) -> FakeBulb:
        return self.clients[-1]


@pytest.fixture(autouse=True)
def _fast(monkeypatch):
    monkeypatch.setattr(device_mod, "HANDSHAKE_TIMEOUT", 0.05)
    monkeypatch.setattr(device_mod, "REPLY_TIMEOUT", 0.2)
    monkeypatch.setattr(device_mod, "IDENTIFY_INTERVAL", 0.0)


@pytest.fixture(autouse=True)
def _no_bond():
    start = len(ALL_CMDS)
    yield
    assert not set(ALL_CMDS[start:]) & set(FORBIDDEN)


@pytest.fixture
def connector(monkeypatch) -> FakeConnector:
    fake = FakeConnector()
    monkeypatch.setattr(device_mod, "establish_connection", fake)
    return fake


@pytest.fixture
def ble_device() -> BLEDevice:
    return BLEDevice(MAC, "LP", details=None)


@pytest.fixture
async def dev(ble_device, connector):
    d = LeproDevice(ble_device)
    yield d
    await d.stop()


async def test_command_connects_handshakes_and_acks(dev, connector, ble_device):
    await dev.turn_on()
    assert len(connector.calls) == 1
    client_class, used_device, name, kwargs = connector.calls[0]
    assert client_class is device_mod.BleakClientWithServiceCache
    assert used_device is ble_device
    assert name == "LP"
    assert kwargs["disconnected_callback"] is not None
    fake = connector.client
    assert [cmd for _, cmd, _ in fake.received] == [CMD_SEARCH, CMD_DP_SET]
    assert fake.received[1][2] == b'{"d1":1}\x00'
    assert dev.state.on is True


async def test_burst_uses_one_connection(dev, connector):
    await asyncio.gather(*(dev.set_white(100 * i + 10, i) for i in range(10)))
    assert len(connector.calls) == 1
    fake = connector.client
    assert len(fake.sent(CMD_SEARCH)) == 1
    sets = fake.sent(CMD_DP_SET)
    assert [plain for _, _, plain in sets] == [
        f'{{"d1":1,"d2":0,"d3":{100 * i + 10},"d4":{i}}}'.encode() + b"\x00"
        for i in range(10)
    ]
    seqs = [seq for seq, _, _ in fake.received]
    assert seqs == sorted(seqs) and len(set(seqs)) == len(seqs)


async def test_idle_disconnect(ble_device, connector):
    dev = LeproDevice(ble_device, idle_disconnect=0.05)
    try:
        await dev.turn_on()
        first = connector.client
        await asyncio.sleep(0.2)
        assert first.is_connected is False
        await dev.turn_off()
        assert len(connector.calls) == 2
        second = connector.client
        assert second is not first and second.is_connected
        assert len(second.sent(CMD_SEARCH)) == 1
        assert second.r != first.r
        assert second.sent(CMD_DP_SET)[0][2] == b'{"d1":0}\x00'
    finally:
        await dev.stop()


async def test_idle_timer_waits_for_running_operation(ble_device, connector):
    dev = LeproDevice(ble_device, idle_disconnect=0.05)
    try:
        await dev.turn_on()
        fake = connector.client
        async with dev._lock:  # an operation in progress
            await asyncio.sleep(0.15)  # the timer fires meanwhile
            assert fake.is_connected
        await asyncio.sleep(0.05)
        assert fake.is_connected is False
    finally:
        await dev.stop()


async def test_nack_raises(dev, connector):
    connector.setup = lambda c: setattr(c, "ack_status", 3)
    with pytest.raises(LeproCommandError):
        await dev.turn_on()
    assert dev.state.on is False


async def test_ack_timeout_raises_connection_error(dev, connector):
    connector.setup = lambda c: setattr(c, "reply_ack", False)
    with pytest.raises(LeproConnectionError):
        await dev.turn_on()
    # The link is reset: the next command reconnects.
    connector.setup = None
    await dev.turn_on()
    assert len(connector.calls) == 2


async def test_connect_failure_raises_connection_error(dev, connector):
    connector.fail = BleakError("no slot")
    with pytest.raises(LeproConnectionError):
        await dev.turn_on()
    connector.fail = None
    await dev.turn_on()
    assert dev.state.on is True


async def test_write_failure_raises_connection_error(dev, connector):
    await dev.turn_on()
    first = connector.client
    first.fail_writes = True
    with pytest.raises(LeproConnectionError):
        await dev.turn_off()
    assert first.is_connected is False  # the link was reset
    await dev.turn_off()
    assert len(connector.calls) == 2


async def test_drop_during_handshake_raises_connection_error(dev, connector):
    def setup(client):
        start_notify = client.start_notify

        async def start_notify_then_drop(uuid, callback):
            await start_notify(uuid, callback)
            client.drop()

        client.start_notify = start_notify_then_drop

    connector.setup = setup
    with pytest.raises(LeproConnectionError):
        await dev.turn_on()
    connector.setup = None
    await dev.turn_on()
    assert dev.state.on is True


async def test_update_reads_report_and_fires_callbacks(dev, connector):
    seen: list[LeproState] = []
    dev.register_callback(seen.append)
    state = await dev.update()
    assert (state.on, state.colour, state.bright, state.temp) == (True, True, 300, 200)
    assert (state.hue, state.sat, state.val) == (120, 100, 300)
    assert dev.state == state
    assert seen == [state]
    assert connector.client.sent(CMD_DP_QUERY)[0][2] == QUERY_PAYLOAD


async def test_update_without_report_raises(dev, connector):
    connector.setup = lambda c: setattr(c, "reports", [])
    with pytest.raises(LeproConnectionError):
        await dev.update()


async def test_malformed_report_is_ignored(dev, connector):
    connector.setup = lambda c: setattr(
        c, "reports", [b"not json\x00", b'{"d5":"zzzzzzzzzzzz"}\x00', REPORT]
    )
    seen: list[LeproState] = []
    dev.register_callback(seen.append)
    state = await dev.update()
    assert state.bright == 300
    assert len(seen) == 1


async def test_callbacks_unregister_and_errors(dev, connector):
    seen: list[bool] = []

    def boom(state):
        raise RuntimeError("callback bug")

    dev.register_callback(boom)
    remove = dev.register_callback(lambda s: seen.append(s.on))
    await dev.turn_on()
    remove()
    await dev.turn_off()
    assert seen == [True]
    assert dev.state.on is False


async def test_optimistic_state(dev, connector):
    await dev.set_white(5, 2000)
    s = dev.state
    assert (s.on, s.colour, s.bright, s.temp) == (True, False, 10, 1000)
    await dev.set_colour(400, 500, 0)
    s = dev.state
    assert (s.on, s.colour, s.hue, s.sat, s.val) == (True, True, 360, 500, 10)
    assert connector.client.sent(CMD_DP_SET)[-1][2] == (
        b'{"d1":1,"d2":1,"d5":"016801F4000A"}\x00'
    )


async def test_firmware_version_after_handshake(dev, connector):
    assert dev.firmware_version is None
    await dev.turn_on()
    assert dev.firmware_version == "2.0.23"


async def test_handshake_without_reply_proceeds_after_3s(dev, connector):
    assert device_mod.HANDSHAKE_TIMEOUT == 0.05  # 3 s, shortened by the fixture
    connector.setup = lambda c: setattr(c, "reply_handshake", False)
    await dev.turn_on()
    assert [cmd for _, cmd, _ in connector.client.received] == [CMD_SEARCH, CMD_DP_SET]
    assert dev.firmware_version is None


def test_default_timeouts():
    assert DEFAULT_TIMEOUTS == (3.0, 5.0, 0.4)
    assert LeproDevice.__init__.__kwdefaults__["idle_disconnect"] == 15.0


async def test_bulb_drop_reconnects(dev, connector):
    await dev.turn_on()
    connector.client.drop()
    await dev.turn_off()
    assert len(connector.calls) == 2
    assert connector.client.sent(CMD_DP_SET)[0][2] == b'{"d1":0}\x00'


async def test_identify_restores_off(dev, connector):
    connector.setup = lambda c: setattr(c, "reports", [b'{"d1":false}\x00'])
    await dev.identify()
    payloads = [p for _, _, p in connector.client.sent(CMD_DP_SET)]
    off, on = b'{"d1":0}\x00', b'{"d1":1}\x00'
    assert payloads == [off, on] * 3 + [off]
    assert dev.state.on is False


async def test_identify_reads_unknown_state_first(dev, connector):
    # Fresh device: the cached state is the default (off), the bulb is on.
    await dev.identify()
    fake = connector.client
    assert [cmd for _, cmd, _ in fake.received][:2] == [CMD_SEARCH, CMD_DP_QUERY]
    payloads = [p for _, _, p in fake.sent(CMD_DP_SET)]
    off, on = b'{"d1":0}\x00', b'{"d1":1}\x00'
    assert payloads == [off, on] * 3
    assert payloads[-1] == on
    assert dev.state.on is True


async def test_identify_falls_back_to_cache_when_query_fails(dev, connector):
    connector.setup = lambda c: setattr(c, "reports", [])
    await dev.identify()
    payloads = [p for _, _, p in connector.client.sent(CMD_DP_SET)]
    off, on = b'{"d1":0}\x00', b'{"d1":1}\x00'
    assert payloads == [off, on] * 3 + [off]
    assert dev.state.on is False


async def test_identify_restores_state_when_a_step_fails(dev, connector):
    await dev.turn_on()  # set 0; known state: on
    connector.client.nack_sets = {3}  # identify: 1 off, 2 on, 3 off (rejected)
    with pytest.raises(LeproCommandError):
        await dev.identify()
    payloads = [p for _, _, p in connector.client.sent(CMD_DP_SET)]
    assert payloads[-1] == b'{"d1":1}\x00'  # restored
    assert dev.state.on is True


async def test_identify_failed_restore_keeps_original_error(dev, connector):
    await dev.turn_on()
    connector.client.nack_sets = {3, 4}  # the step and the restore both fail
    with pytest.raises(LeproCommandError, match='"d1":0'):
        await dev.identify()
    assert connector.client.sent(CMD_DP_SET)[-1][2] == b'{"d1":1}\x00'


async def test_identify_restores_on(dev, connector):
    await dev.turn_on()
    await dev.identify()
    assert connector.client.sent(CMD_DP_QUERY) == []  # state already known
    payloads = [p for _, _, p in connector.client.sent(CMD_DP_SET)]
    off, on = b'{"d1":0}\x00', b'{"d1":1}\x00'
    assert payloads == [on] + [off, on] * 3
    assert dev.state.on is True


async def test_set_ble_device_used_on_next_connect(dev, connector):
    other = BLEDevice(MAC, None, details="proxy")
    dev.set_ble_device(other)
    await dev.turn_on()
    _, used, name, _ = connector.calls[0]
    assert used is other and name == MAC
    assert dev.address == MAC


async def test_stop_disconnects(dev, connector):
    await dev.turn_on()
    await dev.stop()
    assert connector.client.is_connected is False


async def test_never_sends_bond(dev, connector):
    await dev.turn_on()
    await dev.set_white(500, 500)
    await dev.set_colour(120, 1000, 1000)
    await dev.update()
    await dev.identify()
    await dev.stop()
    sent = {cmd for _, cmd, _ in connector.client.received}
    assert sent == {CMD_SEARCH, CMD_DP_SET, CMD_DP_QUERY}
    assert not set(ALL_CMDS) & set(FORBIDDEN)
