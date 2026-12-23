"""Async client of one Lepro bulb.

The connection is opened on demand by the first command, kept while
commands keep coming, and closed after `idle_disconnect` seconds without
any. Every connection starts with a fresh handshake (new random `R`, so a
new session key). One lock serialises connecting and sending, so a burst of
commands shares one connection and reaches the bulb in call order.

A bulb that cannot be reached fails fast: one bounded connection cycle
(`CONNECT_ATTEMPTS` attempts, `CONNECT_TIMEOUT` seconds in all), and the
commands that were queued behind a failed cycle get its error at once
instead of each retrying it.

Only the handshake (0x1000), set (0x1100) and query (0x1102) commands are
sent, plus bond (0x1002) and unbond (0x1004) when `bond()` and `unbond()`
are called. Never Wi-Fi or OTA.
"""

from __future__ import annotations

import asyncio
import logging
import secrets
import time
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager

from bleak import BleakClient
from bleak.backends.characteristic import BleakGATTCharacteristic
from bleak.backends.device import BLEDevice
from bleak_retry_connector import BleakClientWithServiceCache, establish_connection

from .exceptions import (
    BLEAK_EXCEPTIONS,
    LeproCommandError,
    LeproConnectionError,
    LeproError,
)
from .models import LeproState, parse_report
from .protocol import (
    BOND_PAYLOAD,
    CMD_ACK,
    CMD_BOND,
    CMD_BOND_REPLY,
    CMD_DEVINFO,
    CMD_DP_QUERY,
    CMD_DP_REPORT,
    CMD_DP_SET,
    CMD_LOG,
    CMD_SEARCH,
    CMD_UNBOND,
    CMD_UNBOND_REPLY,
    FLAGS_SINGLE,
    IV_DATA,
    IV_HANDSHAKE,
    NOTIFY_UUID,
    QUERY_PAYLOAD,
    STATUS_ALREADY_BONDED,
    WRITE_UUID,
    Frame,
    FrameParser,
    build_frame,
    colour_json,
    decrypt,
    encrypt,
    handshake_plain,
    parse_mac,
    power_json,
    session_key,
    static_key,
    white_json,
)
from .protocol import firmware_version as parse_firmware_version

_LOGGER = logging.getLogger(__name__)

# Seconds. Module-level so tests can shorten them.
HANDSHAKE_TIMEOUT = 3.0  # then carry on without the 0x1001 reply
REPLY_TIMEOUT = 5.0  # for a 0x1101 acknowledgement or a 0x1103 report
IDENTIFY_INTERVAL = 0.4
# An unbonded bulb restarts about 10 s later, which cuts any connection.
RESTART_TIME = 15.0
CONNECT_TIMEOUT = 30.0  # connect (all attempts) + subscribe + handshake

# Connection attempts per cycle (bleak-retry-connector's default is 4).
CONNECT_ATTEMPTS = 2

_HANDSHAKE_REPLIES = frozenset({CMD_DEVINFO})


class _ReplyTimeoutError(LeproConnectionError):
    """The link was up but the bulb did not answer in time."""


class LeproDevice:
    """One Lepro bulb, reached over Bluetooth on demand.

    `max_mtu` (debugging only) caps the MTU announced in the handshake; the
    link's own MTU is never exceeded.
    """

    def __init__(
        self,
        ble_device: BLEDevice,
        *,
        idle_disconnect: float = 15.0,
        max_mtu: int | None = None,
    ) -> None:
        self._ble_device = ble_device
        self._idle_timeout = idle_disconnect
        self._max_mtu = max_mtu
        try:
            self._mac = parse_mac(ble_device.address)
        except ValueError as err:
            raise LeproError(
                f"{ble_device.address!r} is not a Bluetooth MAC address: the bulb's "
                "keys are derived from it (macOS, where bleak only gives UUIDs, "
                "is not supported)"
            ) from err
        self._static_key = static_key(self._mac)
        self._session_key = b""
        self._state = LeproState()
        # False until a report or a full white/colour set: until then
        # `_state` holds (partly) defaults, not what the bulb is doing.
        self._state_known = False
        # Whether `_state.on` is real: also after a bare on/off.
        self._on_known = False
        self._firmware_version: str | None = None
        self._device_info_raw: bytes | None = None
        self._callbacks: list[Callable[[LeproState], None]] = []

        self._lock = asyncio.Lock()
        self._client: BleakClient | None = None
        self._parser = FrameParser()
        self._seq = 1
        # Replies awaited by the running operation, and where to put the first.
        self._pending: tuple[frozenset[int], asyncio.Future[bytes]] | None = None
        self._idle_handle: asyncio.TimerHandle | None = None
        self._idle_task: asyncio.Task[None] | None = None
        self._stopped = False
        # Bumped by every failed connection cycle, with its error.
        self._connect_failures = 0
        self._last_connect_error: LeproConnectionError | None = None

    # Public API

    def set_ble_device(self, ble_device: BLEDevice) -> None:
        """Use this BLEDevice (e.g. a closer proxy) for the next connection."""
        self._ble_device = ble_device

    @property
    def address(self) -> str:
        return self._ble_device.address

    @property
    def state(self) -> LeproState:
        return self._state

    @property
    def state_known(self) -> bool:
        """True once `state` comes from the bulb (a report or a full set).

        A bare turn_on/turn_off is not enough: the brightness and colours
        would still be defaults.
        """
        return self._state_known

    @property
    def firmware_version(self) -> str | None:
        return self._firmware_version

    @property
    def device_info_raw(self) -> bytes | None:
        """Raw 0x1001 device information of the last handshake (None before)."""
        return self._device_info_raw

    async def turn_on(self) -> None:
        await self._set(power_json(True))

    async def turn_off(self) -> None:
        await self._set(power_json(False))

    async def set_white(self, bright: int, temp: int) -> None:
        await self._set(white_json(bright, temp), full=True)

    async def set_colour(self, hue: int, sat: int, val: int) -> None:
        await self._set(colour_json(hue, sat, val), full=True)

    async def update(self) -> LeproState:
        """Query the bulb and wait for its report (0x1103)."""
        async with self._operation():
            await self._exchange(CMD_DP_QUERY, QUERY_PAYLOAD, CMD_DP_REPORT)
        return self._state

    async def bond(self) -> None:
        """Set up a new or reset bulb (blinking blue), as the Lepro app does.

        Until then the bulb does not report its state and may refuse
        commands. Only for a bulb whose advertisement says it is not set up
        (`is_set_up`), and only when its owner asks for it.
        """
        async with self._operation():
            reply = await self._exchange(CMD_BOND, BOND_PAYLOAD, CMD_BOND_REPLY)
            # Already bonded: for instance the reply to a first try was lost.
            self._check_status(reply, "bond", ok=(0, STATUS_ALREADY_BONDED))

    async def unbond(self) -> None:
        """Make the bulb forget its setup: it blinks blue, like a new one.

        It also loses its colour and brightness. Whatever controlled it (the
        Lepro app too) has to set it up again. The bulb restarts about 10 s
        later: before that, do not bond it again (see `rebond`).
        """
        async with self._operation():
            reply = await self._exchange(CMD_UNBOND, BOND_PAYLOAD, CMD_UNBOND_REPLY)
            self._check_status(reply, "unbond")
            self._state = LeproState()
            self._state_known = self._on_known = False

    async def rebond(self) -> None:
        """`unbond`, wait for the bulb to restart, then `bond` (about 20 s).

        Takes a bulb over from whatever had set it up. If it fails halfway,
        the bulb is a new one, to be set up with `bond`.
        """
        await self.unbond()
        async with self._lock:
            await self._disconnect()
        await asyncio.sleep(RESTART_TIME)
        try:
            await self.bond()
        except LeproConnectionError as err:
            _LOGGER.debug("%s: trying to bond again: %s", self.address, err)
            await self.bond()

    async def identify(self) -> None:
        """Blink 3 times (off/on), then leave the bulb as it was."""
        if not self._on_known:
            # A fresh device only has the default state: read the real one.
            # A bulb that cannot be reached fails here, before any blink.
            try:
                await self.update()
            except _ReplyTimeoutError as err:
                # The link was up, only the report is missing: go on.
                _LOGGER.debug("%s: state unknown, assuming the cached one: %s", self.address, err)
        was_on = self._state.on
        steps = [False, True] * 3 + ([] if was_on else [False])
        blinked = False
        try:
            for i, on in enumerate(steps):
                if i:
                    await asyncio.sleep(IDENTIFY_INTERVAL)
                await self._set(power_json(on))
                blinked = True
        except Exception:
            # Best effort: put the bulb back, but report the original error.
            if blinked:
                try:
                    await self._set(power_json(was_on))
                except LeproError as err:
                    _LOGGER.debug("%s: could not restore after identify: %s", self.address, err)
            raise

    def register_callback(self, cb: Callable[[LeproState], None]) -> Callable[[], None]:
        """Call `cb` on every state change. Returns a function that unregisters it."""
        self._callbacks.append(cb)

        def unregister() -> None:
            if cb in self._callbacks:
                self._callbacks.remove(cb)

        return unregister

    async def stop(self) -> None:
        """Disconnect for good.

        Final: every later (or still queued) call raises LeproError without
        connecting; create a new LeproDevice to use the bulb again. A reply
        being awaited fails at once. A connection attempt in progress is
        not waited for: it drops its link itself as soon as it completes.
        """
        self._stopped = True
        self._cancel_idle_timer()
        if self._pending is not None:
            _, fut = self._pending
            if not fut.done():
                fut.set_exception(LeproError(f"{self.address}: stopped"))
        await self._disconnect()
        task = self._idle_task
        if task is not None and not task.done():
            # Let it finish rather than cancel it in the middle of a disconnect.
            await asyncio.wait([task])
        self._idle_task = None

    # Operations

    async def _set(self, payload: bytes, *, full: bool = False) -> None:
        async with self._operation():
            ack = await self._exchange(CMD_DP_SET, payload, CMD_ACK)
            self._check_status(ack, payload.rstrip(b"\x00").decode())
            # Optimistic state: our own JSON reads like a report.
            self._state = parse_report(payload, self._state)
            self._on_known = True
            if full:
                self._state_known = True
            self._fire_callbacks()

    def _check_status(
        self, reply: bytes, text: str, ok: tuple[int, ...] = (0,)
    ) -> None:
        status = int.from_bytes(reply[:4], "big") if len(reply) >= 4 else 0xFFFFFFFF
        if status not in ok:
            raise LeproCommandError(
                f"{self.address}: command {text} rejected (status {status})"
            )

    def _raise_if_stopped(self) -> None:
        if self._stopped:
            raise LeproError(f"{self.address}: stopped")

    @asynccontextmanager
    async def _operation(self) -> AsyncIterator[None]:
        """Hold the lock, make sure the link is up, re-arm the idle timer."""
        self._raise_if_stopped()
        failures = self._connect_failures
        async with self._lock:
            self._raise_if_stopped()
            if self._connect_failures != failures and self._last_connect_error is not None:
                # A connection cycle failed while this one was queued: do not
                # run another full cycle per queued command (stale slider
                # values would replay minutes later). Later calls retry.
                err = self._last_connect_error
                raise LeproConnectionError(str(err)) from err
            self._cancel_idle_timer()
            try:
                await self._ensure_connected()
                yield
            except LeproCommandError:
                raise  # the bulb answered: the link is fine
            except BaseException:
                # Timeout, Bluetooth error or cancellation: the session may be
                # out of step, start over with the next command.
                await self._disconnect()
                raise
            finally:
                self._arm_idle_timer()

    async def _exchange(self, cmd: int, plain: bytes, reply_cmd: int) -> bytes:
        """Send an encrypted command and return the decrypted reply."""
        payload = encrypt(self._session_key, IV_DATA, plain)
        reply = await self._request(cmd, payload, frozenset({reply_cmd}), REPLY_TIMEOUT)
        if reply is None:
            raise _ReplyTimeoutError(
                f"{self.address}: no 0x{reply_cmd:04x} reply to 0x{cmd:04x}"
            )
        return reply

    async def _request(
        self, cmd: int, payload: bytes, replies: frozenset[int], timeout: float
    ) -> bytes | None:
        """Write a frame and wait for one of `replies`. None on timeout."""
        client = self._client
        if client is None:
            raise LeproConnectionError(f"{self.address}: disconnected")
        fut: asyncio.Future[bytes] = asyncio.get_running_loop().create_future()
        self._pending = (replies, fut)
        try:
            frame = build_frame(self._seq, cmd, payload)
            self._seq = (self._seq + 1) & 0xFFFF
            try:
                await client.write_gatt_char(WRITE_UUID, frame, response=True)
            except BLEAK_EXCEPTIONS as err:
                raise LeproConnectionError(
                    f"{self.address}: cannot write 0x{cmd:04x}: {err!r}"
                ) from err
            try:
                return await asyncio.wait_for(fut, timeout)
            except TimeoutError:
                return None
        finally:
            self._pending = None
            if not fut.done():
                fut.cancel()
            elif not fut.cancelled():
                fut.exception()  # mark as retrieved

    # Connection

    async def _ensure_connected(self) -> None:
        if self._client is not None and self._client.is_connected:
            return
        await self._disconnect()
        try:
            async with asyncio.timeout(CONNECT_TIMEOUT):
                await self._connect()
        except TimeoutError as err:
            # Only the overall timeout gets here: _connect converts the rest.
            error = LeproConnectionError(
                f"{self.address}: not connected within {CONNECT_TIMEOUT:g} s"
            )
            self._connect_failed(error)
            raise error from err
        except LeproConnectionError as err:
            self._connect_failed(err)
            raise

    def _connect_failed(self, err: LeproConnectionError) -> None:
        self._connect_failures += 1
        self._last_connect_error = err

    async def _connect(self) -> None:
        """Connect, subscribe and handshake (bounded by the caller)."""
        device = self._ble_device
        try:
            client = await establish_connection(
                BleakClientWithServiceCache,
                device,
                device.name or device.address,
                disconnected_callback=self._on_disconnected,
                ble_device_callback=lambda: self._ble_device,
                max_attempts=CONNECT_ATTEMPTS,
            )
        except BLEAK_EXCEPTIONS as err:
            raise LeproConnectionError(f"{self.address}: cannot connect: {err!r}") from err
        if self._stopped:
            # stop() ran while connecting: drop the new link at once.
            try:
                await client.disconnect()
            except BLEAK_EXCEPTIONS as err:
                _LOGGER.debug("%s: error while disconnecting: %r", self.address, err)
            self._raise_if_stopped()

        # New session: new parser, sequence, random R and key.
        self._client = client
        self._parser = FrameParser()
        self._seq = 1
        r = secrets.randbits(32)
        self._session_key = session_key(self._mac, r)
        # Before subscribing: acquiring it may need the notify characteristic.
        await self._acquire_mtu(client)
        try:
            await client.start_notify(
                NOTIFY_UUID, lambda _char, data: self._on_notify(client, _char, data)
            )
        except BLEAK_EXCEPTIONS as err:
            raise LeproConnectionError(f"{self.address}: cannot subscribe: {err!r}") from err

        mtu = client.mtu_size
        if self._max_mtu is not None:
            mtu = min(mtu, self._max_mtu)  # never more than the link has
        plain = handshake_plain(mtu, r, int(time.time()))
        payload = encrypt(self._static_key, IV_HANDSHAKE, plain)
        _LOGGER.debug("%s: connected (MTU %d), handshake", self.address, mtu)
        devinfo = await self._request(CMD_SEARCH, payload, _HANDSHAKE_REPLIES, HANDSHAKE_TIMEOUT)
        if devinfo is None:
            # Never seen in practice; the reference firmware carries on too.
            _LOGGER.debug("%s: no handshake reply, carrying on", self.address)
        else:
            self._device_info_raw = devinfo
            self._firmware_version = parse_firmware_version(devinfo)
            _LOGGER.debug("%s: ready, firmware %s", self.address, self._firmware_version)

    async def _acquire_mtu(self, client: BleakClient) -> None:
        """On BlueZ, `mtu_size` stays 23 until the MTU is acquired: do it.

        Best effort, as other Home Assistant Bluetooth libraries do. Other
        backends (ESPHome proxies, Windows, macOS) already know the MTU.
        """
        backend = getattr(client, "_backend", None)
        if type(backend).__name__ != "BleakClientBlueZDBus":
            return
        acquire = getattr(backend, "_acquire_mtu", None)
        if acquire is None:
            return
        try:
            await acquire()
        except Exception as err:  # noqa: BLE001 - any failure: keep the small MTU
            _LOGGER.debug(
                "%s: could not acquire the MTU, keeping %d: %r",
                self.address,
                client.mtu_size,
                err,
            )

    async def _disconnect(self) -> None:
        """Close the link (if any).

        Called with the lock held, or by stop(): the link is detached before
        the first await, so two callers never close the same one.
        """
        self._cancel_idle_timer()
        client, self._client = self._client, None
        if client is None:
            return
        _LOGGER.debug("%s: disconnecting", self.address)
        try:
            await client.disconnect()
        except BLEAK_EXCEPTIONS as err:
            _LOGGER.debug("%s: error while disconnecting: %r", self.address, err)

    def _on_disconnected(self, client: BleakClient) -> None:
        """The link dropped (bulb side, or our own disconnect)."""
        if client is not self._client:
            return  # our own disconnect, or an old connection
        _LOGGER.debug("%s: disconnected by the bulb", self.address)
        self._client = None
        self._cancel_idle_timer()
        if self._pending is not None:
            _, fut = self._pending
            if not fut.done():
                fut.set_exception(LeproConnectionError(f"{self.address}: disconnected"))

    # Notifications

    def _on_notify(
        self, client: BleakClient, _char: BleakGATTCharacteristic | None, data: bytearray
    ) -> None:
        if client is not self._client:
            return
        for frame in self._parser.feed(bytes(data)):
            try:
                self._handle_frame(frame)
            except Exception:  # a bad frame must never break the link
                _LOGGER.debug(
                    "%s: ignoring frame 0x%04x", self.address, frame.cmd, exc_info=True
                )

    def _handle_frame(self, frame: Frame) -> None:
        if frame.flags != FLAGS_SINGLE:
            # Fragments are joined by the parser: anything else is unknown.
            _LOGGER.debug(
                "%s: frame 0x%04x with flags 0x%02x (expected 0x%02x)",
                self.address,
                frame.cmd,
                frame.flags,
                FLAGS_SINGLE,
            )
        # Every reply, the handshake one included, uses the session key.
        plain = decrypt(self._session_key, IV_DATA, frame.payload)
        if frame.cmd == CMD_LOG:
            _LOGGER.debug("%s: bulb log %r", self.address, plain)
            return
        if frame.cmd == CMD_DP_REPORT:
            # Raises on a malformed report: the caller logs it and moves on,
            # and an update() waiting for a report keeps waiting.
            self._state = parse_report(plain, self._state)
            self._state_known = True
            self._on_known = True
            self._fire_callbacks()
        if self._pending is not None:
            replies, fut = self._pending
            if frame.cmd in replies and not fut.done():
                fut.set_result(plain)

    def _fire_callbacks(self) -> None:
        for cb in list(self._callbacks):
            try:
                cb(self._state)
            except Exception:
                _LOGGER.exception("%s: error in a state callback", self.address)

    # Idle timer

    def _arm_idle_timer(self) -> None:
        self._cancel_idle_timer()
        if self._client is None:
            return
        self._idle_handle = asyncio.get_running_loop().call_later(
            self._idle_timeout, self._on_idle
        )

    def _cancel_idle_timer(self) -> None:
        if self._idle_handle is not None:
            self._idle_handle.cancel()
            self._idle_handle = None

    def _on_idle(self) -> None:
        self._idle_handle = None
        if self._idle_task is None or self._idle_task.done():
            self._idle_task = asyncio.get_running_loop().create_task(
                self._disconnect_when_idle()
            )

    async def _disconnect_when_idle(self) -> None:
        # Take the lock: never cut a running operation.
        async with self._lock:
            if self._idle_handle is not None or self._client is None:
                return  # an operation ran meanwhile and re-armed the timer
            _LOGGER.debug("%s: idle", self.address)
            await self._disconnect()
