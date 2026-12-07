"""Check that every version number in the repository agrees.

Usage: check_versions.py [X.Y.Z]

APP_VERSION (firmware), the library's pyproject.toml version, its
__version__, the integration's manifest.json version and its lepro-ble pin
must all be equal. On a tag (GITHUB_REF refs/tags/vX.Y.Z, or an explicit
X.Y.Z argument) they must also equal the tag's version.
"""

import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def find(path, pattern, what):
    text = (ROOT / path).read_text(encoding="utf-8")
    match = re.search(pattern, text, re.MULTILINE)
    if not match:
        sys.exit(f"::error::{what} not found in {path}")
    return match.group(1)


def main():
    manifest = json.loads(
        (ROOT / "custom_components/lepro_ble/manifest.json").read_text(encoding="utf-8")
    )
    pins = [
        r.split("==", 1)[1] for r in manifest.get("requirements", [])
        if r.startswith("lepro-ble==")
    ]
    versions = {
        "firmware/src/App.h APP_VERSION":
            find("firmware/src/App.h", r'^#define APP_VERSION "([^"]+)"', "APP_VERSION"),
        "python/pyproject.toml version":
            find("python/pyproject.toml", r'^version\s*=\s*"([^"]+)"', "version"),
        "python/src/lepro_ble/__init__.py __version__":
            find("python/src/lepro_ble/__init__.py", r'^__version__\s*=\s*"([^"]+)"', "__version__"),
        "manifest.json version": manifest.get("version", ""),
        "manifest.json lepro-ble pin": pins[0] if len(pins) == 1 else "",
    }

    tag = None
    if len(sys.argv) > 1:
        tag = sys.argv[1].removeprefix("v")
    elif os.environ.get("GITHUB_REF", "").startswith("refs/tags/v"):
        tag = os.environ["GITHUB_REF"].removeprefix("refs/tags/v")
    if tag is not None:
        versions["tag"] = tag

    for name, value in versions.items():
        print(f"{name}: {value or '(missing)'}")
    if "" in versions.values() or len(set(versions.values())) != 1:
        print("::error::Version numbers do not agree")
        sys.exit(1)
    print("OK")


if __name__ == "__main__":
    main()
