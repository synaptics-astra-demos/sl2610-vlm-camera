"""Parse /home/root/boot_signatures.log (board-persistent) into a table.

Flags: rate collapse (<40/10s = display pipeline stall), service not active,
OOM present, underruns after the boot window (last underrun timestamp > 40s).
"""
import re
import sys

PATH = sys.argv[1] if len(sys.argv) > 1 else "C:/Users/Breidy/boot_signatures.log"

blocks = []
cur = None
for line in open(PATH, errors="replace"):
    line = line.rstrip("\n")
    if line.startswith("=== boot"):
        if cur:
            blocks.append(cur)
        cur = {"head": line}
    elif cur is not None and "=" in line:
        k, _, v = line.partition("=")
        cur[k] = v.strip()
if cur:
    blocks.append(cur)

print(f"{len(blocks)} boots\n")
print("boot-time            up     underruns  last_underrun_t  stateclk  svc      rate/10s  oom  flag")
for b in blocks:
    head = b.get("head", "")
    t = head.split()[2] + " " + head.split()[3] if len(head.split()) > 3 else head
    up = b.get("up", "?")
    und = b.get("underruns", "?")
    last_u = b.get("last", "")
    m = re.search(r"\[\s*(\d+\.\d+)\]", last_u)
    last_t = float(m.group(1)) if m else -1
    sc = b.get("stateclock", "?")
    svc = b.get("svc", "?")
    rate = b.get("rate", "?")
    oom = b.get("oom", "?")
    flags = []
    try:
        if int(rate) < 40:
            flags.append("RATE-COLLAPSE")
    except ValueError:
        flags.append("rate?")
    if svc != "active":
        flags.append("svc=" + svc)
    if oom not in ("0", "?"):
        flags.append("OOM")
    if last_t > 40:
        flags.append("underrun-in-run")
    if sc not in ("0", "?"):
        flags.append("stateclock=" + sc)
    print(f"{t:<20} {up:<6} {und:<10} {last_t:<16} {sc:<9} {svc:<8} {rate:<9}  {oom:<4} {','.join(flags) or 'ok'}")
