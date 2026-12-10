#!/usr/bin/env python3
"""U-Boot environment editor for the SL26xx boards (no FTDI needed).

The U-Boot environment on the SL26xx boards is a redundant pair in the
MMC (platform defconfig: CONFIG_ENV_IS_IN_MMC +
CONFIG_SYS_REDUNDAND_ENVIRONMENT, CONFIG_ENV_OFFSET=0x3ff0000,
CONFIG_ENV_OFFSET_REDUND=0x4ff0000, CONFIG_ENV_SIZE=0x10000), i.e.

    env A: /dev/mmcblk0p9 @ 0xdf0000
    env B: /dev/mmcblk0p10 @ 0xff0000

Each is a complete U-Boot env image, which the stock
fw_printenv/fw_setenv (libubootenv) cannot address with this image's
two-device /etc/fw_env.config (it switches to a "redundant" format with a
flags byte that U-Boot never writes). This tool writes both copies in
U-Boot's native format:

    [crc32: 4 bytes, little-endian]
    [data:   0x10000 bytes, null-terminated "var=value" records, 0x00-padded]

Usage (on the board, as root):
    python3 uboot_env.py                     # print the environment
    python3 uboot_env.py --set k=v [--set ...]
    python3 uboot_env.py --unset k [--unset ...]
    python3 uboot_env.py --backup /path/file
"""
import os
import struct
import sys
import zlib

# (dev, offset) pairs: the redundant env A and env B locations
# env locations: the klamath platform defconfig pair plus the locations in
# the image's /etc/fw_env.config. All three are seeded with the same image,
# so it does not matter which copy the running U-Boot build reads.
LOCS = ((0x03FD0000, "/dev/mmcblk0p7 @ 0xdf0000"),
        (0x03FF0000, "/dev/mmcblk0p9 @ 0xdf0000"),
        (0x04FF0000, "/dev/mmcblk0p10 @ 0xff0000"))
DEV = os.environ.get("UBOOT_ENV_DEV", "/dev/mmcblk0")
REGION = 0x10000
OFFSET_CRC = 0
OFFSET_FLAGS = 4
OFFSET_DATA = 5
DATA = REGION - OFFSET_DATA

# the U-Boot build's compiled-in default environment (extracted from the
# u-boot image); used as the base when the board has no env written yet
STOCK_DEFAULTS = [
    "bootcmd=bootmmc",
    "bootcount=0",
    "bootdelay=0",
    "baudrate=115200",
    "autoload=0",
    "preboot=show_logo;",
    "loadaddr=0xcf00000",
    "bootlimit=3",
    "mtdids=",
    "mtdparts=",
    "usb_pgood_delay=3000",
    "upgrade_available=0",
    "altbootcmd=if test ${boot_slot} = 1; then bootslot set b; bootcount reset;bootcount reset; run bootcmd; else bootslot set a; bootcount reset; bootcount reset; run bootcmd; fi",
]



def read_region(offset):
    with open(DEV, "rb") as f:
        f.seek(offset)
        return f.read(REGION)



def parse(img):
    """Return (ok, {var: value}). ok=False means CRC invalid / empty region."""
    (stored,) = struct.unpack("<I", img[OFFSET_CRC:OFFSET_CRC + 4])
    if stored in (0, 0xFFFFFFFF):
        return False, {}
    if (zlib.crc32(img[OFFSET_DATA:OFFSET_DATA + DATA]) & 0xFFFFFFFF) != stored:
        return False, {}
    env = {}
    for rec in img[OFFSET_DATA:].split(b"\x00"):
        if not rec:
            continue
        try:
            k, _, v = rec.decode().partition("=")
        except UnicodeDecodeError:
            continue
        env[k] = v
    return True, env



def build(env):
    body = b""
    for k, v in env.items():
        body += ("%s=%s" % (k, v)).encode() + b"\x00"
    body = body.ljust(DATA, b"\x00")
    crc = zlib.crc32(body) & 0xFFFFFFFF
    # vendor env layout: [crc32 LE][flags byte][data]
    return struct.pack("<I", crc) + b"\x00" + body



def load():
    """Current env: the first valid location, else None."""
    for offset, name in LOCS:
        try:
            ok, env = parse(read_region(offset))
        except OSError:
            continue
        if ok and env:
            return env
    return None



def main():
    args = sys.argv[1:]
    sets, unsets, show_all = [], [], False
    i = 0
    while i < len(args):
        if args[i] == "--all":
            show_all = True
            i += 1
        elif args[i] == "--set":
            if "=" not in args[i + 1]:
                sys.exit("usage: --set key=value")
            sets.append(args[i + 1])
            i += 2
        elif args[i] == "--unset":
            unsets.append(args[i + 1])
            i += 2
        elif args[i] == "--backup":
            try:
                with open(args[i + 1], "wb") as f:
                    f.write(read_region(LOCS[0][0]))
                print("success: backed up %s to %s" % (LOCS[0][1], args[i + 1]))
            except OSError as e:
                print("failure: backup: %s" % e)
                sys.exit(1)
            return
        else:
            sys.exit(__doc__)

    if not sets and not unsets:
        env = load()
        if env is None:
            print("failure: no valid U-Boot environment found")
            sys.exit(1)
        print("success: valid U-Boot environment (%d variables)" % len(env))
        for k in ("dtbo", "preboot", "bootcmd"):
            if k in env:
                print("  %s=%s" % (k, env[k]))
        if show_all:
            for k, v in env.items():
                print("%s=%s" % (k, v))
        return

    env = load()
    if env is None:
        env = dict((s.partition("=")[0], s.partition("=")[2]) for s in STOCK_DEFAULTS)
        print("note: no environment on the board yet - starting from the build's stock defaults")
    for s in sets:
        k, _, v = s.partition("=")
        env[k] = v
    for u in unsets:
        env.pop(u, None)
    img = build(env)
    assert (zlib.crc32(img[OFFSET_DATA:OFFSET_DATA + DATA]) & 0xFFFFFFFF) == struct.unpack("<I", img[OFFSET_CRC:OFFSET_CRC + 4])[0]
    for offset, name in LOCS:
        fd = os.open(DEV, os.O_WRONLY)
        try:
            os.lseek(fd, offset, 0)
            off = 0
            while off < len(img):
                off += os.write(fd, img[off:])
            os.fsync(fd)
        finally:
            os.close(fd)
    os.system("sync")
    ok, newenv = parse(read_region(LOCS[0][0]))
    if not ok:
        print("failure: write verify - CRC mismatch after writing")
        sys.exit(1)
    print("success: environment updated (%d variables, %d redundant copies, CRC verified)"
          % (len(newenv), len(LOCS)))
    for k in ("dtbo", "preboot"):
        if k in newenv:
            print("  %s=%s" % (k, newenv[k]))



if __name__ == "__main__":
    main()
