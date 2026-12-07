"""State model of a Lepro bulb."""

from __future__ import annotations

import json
from dataclasses import dataclass, replace


@dataclass
class LeproState:
    on: bool = False
    colour: bool = False
    bright: int = 1000
    temp: int = 500
    hue: int = 0
    sat: int = 1000
    val: int = 1000


def parse_report(payload: bytes, base: LeproState) -> LeproState:
    """Merge a data point report (0x1103 payload) into `base`.

    Keys missing from the report keep their value from `base`.
    """
    data = json.loads(payload.rstrip(b"\x00"))
    s = replace(base)
    if "d1" in data:
        s.on = bool(data["d1"])
    if "d2" in data:
        s.colour = data["d2"] == 1
    if "d3" in data:
        s.bright = int(data["d3"])
    if "d4" in data:
        s.temp = int(data["d4"])
    d5 = data.get("d5")
    if isinstance(d5, str) and len(d5) == 12:
        s.hue = int(d5[0:4], 16)
        s.sat = int(d5[4:8], 16)
        s.val = int(d5[8:12], 16)
    return s
