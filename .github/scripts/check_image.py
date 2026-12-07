"""Check the merged factory image and the ESP Web Tools manifest.

Usage: check_image.py IMAGE MANIFEST [--set-version X.Y.Z]

The image must start with an ESP32-C3 bootloader at 0x0, hold the partition
table at 0x8000 and an ESP32-C3 app at 0x10000 that fits in its partition.
The manifest must be a valid ESP Web Tools manifest that flashes this image,
by its file name, at offset 0. With --set-version, the manifest's version is
updated (used when the installer page is deployed).
"""

import argparse
import json
import os
import struct
import sys

ESP_IMAGE_MAGIC = 0xE9
CHIP_ID_ESP32C3 = 5
PARTITION_MAGIC = b"\xaa\x50"
PARTITION_TABLE_OFFSET = 0x8000
APP_OFFSET = 0x10000
CHIP_FAMILIES = {
    "ESP32", "ESP32-C2", "ESP32-C3", "ESP32-C5", "ESP32-C6", "ESP32-C61",
    "ESP32-H2", "ESP32-P4", "ESP32-S2", "ESP32-S3", "ESP8266",
}

errors = []


def check(cond, msg):
    if not cond:
        errors.append(msg)
    return cond


def check_app_header(data, offset, what):
    if not check(len(data) >= offset + 24, f"{what}: image too short"):
        return
    check(data[offset] == ESP_IMAGE_MAGIC,
          f"{what}: no ESP image at 0x{offset:x} (byte 0x{data[offset]:02x})")
    chip_id = struct.unpack_from("<H", data, offset + 12)[0]
    check(chip_id == CHIP_ID_ESP32C3,
          f"{what}: built for chip id {chip_id}, expected {CHIP_ID_ESP32C3} (ESP32-C3)")


def check_image(path):
    with open(path, "rb") as f:
        data = f.read()
    print(f"{path}: {len(data)} bytes")
    check_app_header(data, 0, "bootloader")
    check_app_header(data, APP_OFFSET, "app")

    # Partition table: 32-byte entries, ended by 0xFF padding or the MD5 entry.
    app_size = None
    pos = PARTITION_TABLE_OFFSET
    if check(data[pos:pos + 2] == PARTITION_MAGIC, "no partition table at 0x8000"):
        while data[pos:pos + 2] == PARTITION_MAGIC:
            ptype, subtype, offset, size = struct.unpack_from("<BBII", data, pos + 2)
            name = data[pos + 12:pos + 28].rstrip(b"\0").decode()
            print(f"  partition {name:9} type {ptype} sub 0x{subtype:02x} "
                  f"at 0x{offset:06x}, 0x{size:06x} bytes")
            if ptype == 0 and offset == APP_OFFSET:
                app_size = size
            pos += 32
    if check(app_size is not None, "no app partition at 0x10000"):
        used = len(data) - APP_OFFSET
        print(f"  app uses {used} of {app_size} bytes ({100 * used // app_size}%)")
        check(used <= app_size, "app does not fit in its partition")


def check_manifest(path, image_name, set_version):
    with open(path, encoding="utf-8") as f:
        manifest = json.load(f)
    if set_version:
        manifest["version"] = set_version
        with open(path, "w", encoding="utf-8") as f:
            json.dump(manifest, f, indent=2)
            f.write("\n")
    print(f"{path}: {manifest.get('name')} {manifest.get('version')}")
    check(isinstance(manifest.get("name"), str) and manifest["name"], "manifest: no name")
    check(isinstance(manifest.get("version"), str) and manifest["version"], "manifest: no version")
    builds = manifest.get("builds")
    if not check(isinstance(builds, list) and builds, "manifest: no builds"):
        return
    families = [b.get("chipFamily") for b in builds]
    for fam in families:
        check(fam in CHIP_FAMILIES, f"manifest: unknown chipFamily {fam!r}")
    check("ESP32-C3" in families, "manifest: no ESP32-C3 build")
    for build in builds:
        parts = build.get("parts")
        if not check(isinstance(parts, list) and parts, "manifest: build without parts"):
            continue
        for part in parts:
            check(isinstance(part.get("path"), str), f"manifest: part without path: {part}")
            check(isinstance(part.get("offset"), int), f"manifest: part offset must be a number: {part}")
        if build.get("chipFamily") == "ESP32-C3":
            check([(p.get("path"), p.get("offset")) for p in parts] == [(image_name, 0)],
                  f"manifest: the ESP32-C3 build must flash {image_name} at offset 0")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("image")
    parser.add_argument("manifest")
    parser.add_argument("--set-version")
    args = parser.parse_args()
    check_image(args.image)
    check_manifest(args.manifest, os.path.basename(args.image), args.set_version)
    if errors:
        for e in errors:
            print(f"::error::{e}")
        sys.exit(1)
    print("OK")


if __name__ == "__main__":
    main()
