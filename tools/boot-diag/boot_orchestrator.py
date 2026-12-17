"""Boot-variance tester v4: zero serial parsing.

Per cycle: wait for the board prompt, log in, let the demo settle 60s, run the
board-side probe (which appends its own signature to /home/root/boot_signatures.log),
wait, reboot. The matrix here only records cycle boundaries; all signatures live
on the board, persistent across reboots.
"""
import os
import re
import time

SEND = "C:/Users/Breidy/ser_send4.txt"
LOG = "C:/Users/Breidy/ser_log4.txt"
OUT = "C:/Users/Breidy/boot_matrix.txt"

offset = 0


def send(text):
    with open(SEND, "w") as f:
        f.write(text)


def read_new():
    global offset
    try:
        size = os.path.getsize(LOG)
    except OSError:
        return ""
    if size < offset:
        offset = 0
    with open(LOG, "r", errors="replace") as f:
        f.seek(offset)
        data = f.read()
    offset = size
    return data


def wait_for(pattern, timeout):
    t0 = time.time()
    buf = ""
    while time.time() - t0 < timeout:
        buf += read_new()
        if re.search(pattern, buf):
            return buf
        time.sleep(2)
    return buf


def main():
    for cyc in range(8):
        wait_for(r"login:|root@sl2619-coralboard", 240)
        time.sleep(2)
        send("\nroot\n")
        wait_for(r"root@sl2619-coralboard", 60)
        time.sleep(60)  # let the demo service settle and stream
        send("sh /home/root/bootprobe.sh\n")
        time.sleep(25)  # probe sleeps 10s for the rate sample
        with open(OUT, "a") as f:
            f.write("cycle %d: probe launched %s\n" % (cyc, time.strftime("%H:%M:%S")))
            f.flush()
        send("reboot\n")
        time.sleep(5)
    with open(OUT, "a") as f:
        f.write("ORCHESTRATOR_DONE\n")


if __name__ == "__main__":
    main()
