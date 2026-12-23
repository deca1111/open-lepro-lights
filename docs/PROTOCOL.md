# Lepro BLE protocol

This document describes how Lepro Bluetooth bulbs talk to their phone app,
as observed on a **Lepro B1** (firmware 2.0.23). It was written from BLE
captures and black-box testing, for interoperability. It contains no code
from Lepro.

Everything below was checked against real hardware with the firmware in this
repository. Points that are still guesses are marked as such.

## Overview

- The bulb is a BLE peripheral that advertises the name **`LP`**.
- There is **no BLE pairing** and no PIN. Any central can connect.
- All messages go through one GATT service, in small binary frames.
- Every frame payload is encrypted with AES-128-CBC. The keys are derived
  from the bulb's MAC address and a constant shared by all bulbs, so this
  hides the traffic but does not authenticate anyone (see
  [Security notes](#security-notes)).
- Once the session is open, the bulb is driven with small JSON documents
  ("data points"), like `{"d1":1}` to switch it on.

## Advertising

| Field | Value on a B1 |
|---|---|
| Local name | `LP` |
| Service UUID | `0xA501` (`0000a501-0000-1000-8000-00805f9b34fb`), **not** the GATT service below |
| Manufacturer data, company `0x504C` | `20 02 01` + MAC address (6 bytes) + `00 00 00 35` |

The first byte of the manufacturer data tells whether the bulb is set up:
`20` on a new or reset bulb (blinking blue), `A0` once it is bonded. This was
seen on one bulb only; the other bytes are not understood.

## GATT

| Role | UUID |
|---|---|
| Service | `1e2aa501-7292-4263-a8f1-be907f039a1f` |
| Write (central → bulb), with response | `1e2aa502-7292-4263-a8f1-be907f039a1f` |
| Notify (bulb → central) | `1e2aa503-7292-4263-a8f1-be907f039a1f` |

Subscribe to notifications on `…a503` before sending anything. A larger MTU
is recommended (247 works); the handshake tells the bulb the usable size.

## Frame format

All integers are big-endian.

```
offset  size  field
0       2     CRC-16/ARC of bytes 2..end
2       1     magic, always 0x5A
3       1     flags, 0x50 for a single-frame message (see Fragments)
4       2     sequence number (incremented by the sender for each frame)
6       2     command
8       2     payload length
10      n     payload (AES-128-CBC, PKCS#7 padding, so n is a multiple of 16)
```

CRC-16/ARC: polynomial 0x8005 reflected (0xA001), initial value 0, no final
XOR. Notifications may split a frame across several packets, or carry more
than one frame: reassemble using the length field.

### Fragments

When the handshake announces a small MTU, the bulb splits its longer replies.
Each fragment is a frame with its own header and CRC:

| Flags | Fragment | Bytes 6-7 |
|---|---|---|
| `0x51` | first | total payload length, **instead of the command** |
| `0x52` | middle | command |
| `0x53` | last | command |

Bytes 8-9 hold the length of the fragment, and the sequence number goes up by
one with each fragment. Join the payloads, then decrypt. With an announced MTU
of 23, the 80-byte reply `0x1001` comes as 8 fragments of 10 bytes.

## Encryption

AES-128 in CBC mode with PKCS#7 padding. Two key/IV pairs are used:

```
BASE           = 34 ae b4 35 22 13 0e cf f4 d2 52 5e 6c 29 0b f9
IV_HANDSHAKE   = 2c 7e ef e2 94 7e 63 5d e0 9c 73 bd 32 ed f3 e3
IV_DATA        = 50 e2 3b 11 1c c0 ae 87 31 f5 f3 e7 73 ab c4 76
```

With `MAC = m0:m1:m2:m3:m4:m5` (as advertised, most significant byte first):

```
static key   = m3 m4 m5 | BASE[3..15]
session key  = m3 m4 m5 | R (4 bytes, big-endian) | BASE[7..15]
```

`R` is a random 32-bit value chosen by the central for each connection. The
IV is the same fixed value for every message (it is not chained between
messages).

## Opening a session

1. Connect, subscribe to `…a503`.
2. Pick a random `R`.
3. Send command **0x1000**, encrypted with the **static key** and
   `IV_HANDSHAKE`. The 16-byte plaintext is four big-endian u32:

   ```
   5A 5A A5 A5 | MTU - 3 | R | current Unix time (seconds)
   ```

   The bulb has no clock, so it takes the time from here. Any plausible time
   works.
4. The bulb answers **0x1001**, encrypted with the **session key** and
   `IV_DATA` (72 bytes of device information on a B1). It ends with the
   firmware version and three more bytes of unknown meaning:
   `02 00 17 01 00 00` = 2.0.23.
5. From now on, everything in both directions uses the session key and
   `IV_DATA`.

## Setting up a new bulb

A new or reset bulb blinks blue. In that state it opens sessions, but it does
not answer queries (`0x1102`) and may refuse commands (`0x1101` with status 1).

Send the **bond** command `0x1002` once, in a normal session. The bulb answers
`0x1003` with status 0, stops blinking, and works normally from then on. It
remembers this, and no other step of the official app is needed.

Only bond a bulb whose advertisement says it is not set up, and only when its
owner asks for it: neighbours' new bulbs are visible too.

To reset a bulb, switch it off and on 3 or 4 times, waiting 2 seconds each
time, until it blinks blue. The **unbond** command `0x1004` does the same over
Bluetooth: same payload as bond, answered by `0x1005` with status 0. The bulb
forgets its setup, colour and brightness, and advertises `20` again. About
10 seconds later it restarts, which cuts any connection: wait 15 seconds before
bonding it again.

Bonding does not give the bulb an owner. The static key depends only on the
bulb's address, and no secret is exchanged: a bonded bulb still accepts sessions
from any other controller, one at a time. After an unbond and a new bond by Home
Assistant, the Lepro app could still control the bulb (seen on a B1, 2.0.23).

A new bulb stops blinking after a few minutes and lights up warm white. It still
advertises `20` and can still be bonded.

## Commands

| Command | Direction | Payload (decrypted) |
|---|---|---|
| `0x1000` | → bulb | handshake, see above |
| `0x1001` | ← bulb | device information |
| `0x1002` | → bulb | bond: u32 `5A5AA5A5`, u32 0 (new bulb only) |
| `0x1003` | ← bulb | bond reply: u32 status (7 = already bonded) |
| `0x1004` | → bulb | unbond: same payload as `0x1002` |
| `0x1005` | ← bulb | unbond reply: u32 status |
| `0x1100` | → bulb | set data points: JSON object, **NUL-terminated** |
| `0x1101` | ← bulb | acknowledgement: u32 status, 0 = OK |
| `0x1102` | → bulb | query data points: JSON array of keys, NUL-terminated |
| `0x1103` | ← bulb | data point report: JSON object |
| `0xAAAA` | ← bulb | error: u32 status (4 was seen for a query without the final NUL) |
| `0x2000` | ← bulb | internal debug log (text), can be ignored |

The bulb does not send `0x1103` reports by itself after a change: query
with `0x1102` when you need the current state, e.g.
`["d1","d2","d3","d4","d5"]`.

## Data points

| Key | Meaning | Values |
|---|---|---|
| `d1` | power | `0` off, `1` on (reports may use `true`/`false`) |
| `d2` | mode | `0` white, `1` colour (other values exist for scenes, untested) |
| `d3` | white brightness | `10`–`1000` |
| `d4` | white colour temperature | `0` warm – `1000` cool |
| `d5` | colour | string `"HHHHSSSSVVVV"`: three 4-digit hex numbers, hue `0`–`360`, saturation `0`–`1000`, value (brightness) `0`–`1000` |

Several keys can be sent at once. Examples:

```json
{"d1":1,"d2":0,"d3":1000,"d4":0}
{"d1":1,"d2":1,"d5":"00E103E80320"}
```

The second one is hue 225 (blue), saturation 100 %, brightness 80 %.

## Test vector

`{"d1":0}` + NUL, MAC `fc:e8:c0:11:6d:16`, `R = 0x6B8B4567`, sequence `0x30`,
command `0x1100` gives this frame:

```
2bdb 5a 50 0030 1100 0010 17c9c37ce60b78bf3176c95018f8b299
```

The firmware checks itself against it at every boot.

## Security notes

The key material is the same for every bulb except for the last three bytes
of the MAC, which the bulb broadcasts. In practice anyone within Bluetooth
range who knows this protocol (or simply has the Lepro app) can control the
bulb. That is how the bulb is designed; this project does not make it worse,
but it cannot fix it either.

## Open questions

Contributions welcome, especially captures from other Lepro models:

- Other `d2` modes (scenes, music) and the data points behind them.
- Whether a bulb accepts several BLE connections at once.
- Which other Lepro models use the same protocol.
