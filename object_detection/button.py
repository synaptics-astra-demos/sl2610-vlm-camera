"""Physical capture button (gpiod edge events).

Standalone so run_gui.py can trigger its shutter from a wired button
(e.g. the Coralboard GPIO header) in addition to the on-screen touch shutter.
"""

import ctypes
import os
import select
import threading
import time


def log(msg):
    t = time.time()
    print(time.strftime("%H:%M:%S", time.localtime(t)) + ".%03d " % int((t % 1) * 1000) + msg, flush=True)
    try:
        os.fsync(1)
    except OSError:
        pass


class Button:
    """gpiod v2 edge-event button reader (libgpiod 2.1.2 API, as on this
    board). Falling edge = press. Runs in a daemon thread; .take() returns
    True once per press until .clear()."""

    def __init__(self, chip, line, debounce_us=1000):
        L = ctypes.CDLL("libgpiod.so.3", use_errno=True)
        L.gpiod_chip_open.argtypes = [ctypes.c_char_p]
        L.gpiod_chip_open.restype = ctypes.c_void_p
        L.gpiod_request_config_new.restype = ctypes.c_void_p
        L.gpiod_line_config_new.restype = ctypes.c_void_p
        L.gpiod_request_config_set_consumer.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
        L.gpiod_line_settings_new.restype = ctypes.c_void_p
        L.gpiod_line_settings_set_direction.argtypes = [ctypes.c_void_p, ctypes.c_int]
        L.gpiod_line_settings_set_edge_detection.argtypes = [ctypes.c_void_p, ctypes.c_int]
        L.gpiod_line_settings_set_debounce_period_us.argtypes = [ctypes.c_void_p, ctypes.c_uint]
        L.gpiod_line_config_add_line_settings.argtypes = [ctypes.c_void_p,
                                                          ctypes.POINTER(ctypes.c_uint),
                                                          ctypes.c_size_t, ctypes.c_void_p]
        L.gpiod_chip_request_lines.argtypes = [ctypes.c_void_p, ctypes.c_void_p,
                                               ctypes.c_void_p]
        L.gpiod_chip_request_lines.restype = ctypes.c_void_p
        L.gpiod_line_request_reconfigure_lines.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        L.gpiod_line_request_wait_edge_events.argtypes = [ctypes.c_void_p]
        L.gpiod_line_request_read_edge_events.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        L.gpiod_line_request_read_edge_events.restype = ctypes.c_uint
        L.gpiod_edge_event_buffer_new.argtypes = [ctypes.c_uint]
        L.gpiod_edge_event_buffer_new.restype = ctypes.c_void_p
        L.gpiod_edge_event_buffer_get_event.argtypes = [ctypes.c_void_p, ctypes.c_uint]
        L.gpiod_edge_event_buffer_get_event.restype = ctypes.c_void_p
        L.gpiod_edge_event_get_event_type.argtypes = [ctypes.c_void_p]
        L.gpiod_edge_event_get_event_type.restype = ctypes.c_int
        L.gpiod_line_request_get_fd.argtypes = [ctypes.c_void_p]
        L.gpiod_line_request_get_fd.restype = ctypes.c_int
        L.gpiod_line_request_get_value.argtypes = [ctypes.c_void_p, ctypes.c_uint]
        L.gpiod_line_request_get_value.restype = ctypes.c_int
        self._L = L
        self._ev = threading.Event()
        threading.Thread(target=self._run, args=(chip, line, debounce_us),
                         daemon=True).start()

    def _run(self, chip, line, debounce_us):
        L = self._L
        c = L.gpiod_chip_open(("/dev/" + chip).encode())
        if not c:
            log("button: CHIP OPEN FAILED errno=%d" % ctypes.get_errno()); return
        rcfg = L.gpiod_request_config_new()
        L.gpiod_request_config_set_consumer(rcfg, b"vtf-button")
        lcfg = L.gpiod_line_config_new()
        st = L.gpiod_line_settings_new()
        L.gpiod_line_settings_set_direction(st, 1)          # input
        L.gpiod_line_settings_set_edge_detection(st, 3)     # BOTH
        L.gpiod_line_settings_set_debounce_period_us(st, debounce_us)
        offs = (ctypes.c_uint * 1)(line)
        if L.gpiod_line_config_add_line_settings(lcfg, offs, 1, st):
            log("button: ADD SETTINGS FAILED"); return
        req = L.gpiod_chip_request_lines(c, rcfg, lcfg)
        if not req:
            log("button: LINE REQUEST FAILED errno=%d (%s)" % (
                ctypes.get_errno(), os.strerror(ctypes.get_errno()))); return
        rc = L.gpiod_line_request_reconfigure_lines(req, lcfg)
        if rc:
            log("button: RECONFIGURE FAILED rc=%d errno=%d (%s)" % (
                rc, ctypes.get_errno(), os.strerror(ctypes.get_errno()))); return
        log("button: edge thread ARMED on %s:%d" % (chip, line))
        buf = L.gpiod_edge_event_buffer_new(8)
        # gpiod can emit a spurious edge for the initial line state right
        # after reconfigure; drain it so startup isn't counted as a press.
        time.sleep(0.05)
        L.gpiod_line_request_read_edge_events(req, buf)
        fd = L.gpiod_line_request_get_fd(req)
        v0 = L.gpiod_line_request_get_value(req, 0)
        # Hybrid reader: kernel edge events (fast path) + a 5 ms level poll
        # (backstop). The kernel debounce swallows pulses shorter than the
        # debounce window, so light taps would otherwise never produce an
        # edge event at all. Contact-bounce noise is still handled by the
        # 0.4 s software debounce in the main loop.
        last_level = 1 if v0 < 0 else v0
        try:
            while True:
                ready, _, _ = select.select([fd], [], [], 0.005)
                if ready:
                    n = L.gpiod_line_request_read_edge_events(req, buf)
                    for i in range(n):
                        t = L.gpiod_edge_event_get_event_type(
                            L.gpiod_edge_event_buffer_get_event(buf, i))
                        log("gpio: raw edge type=%d" % t)
                        if t in (2, 4):                            # FALLING(_NOISE)
                            last_level = 0
                            self._ev.set()
                        elif t in (1, 3):                          # RISING(_NOISE)
                            last_level = 1
                else:
                    v = L.gpiod_line_request_get_value(req, 0)
                    if v < 0:
                        v = last_level
                    if v == 0 and last_level == 1:
                        log("gpio: level press (poll backstop)")
                        self._ev.set()
                    last_level = v
        except Exception as e:
            log("gpio: EDGE THREAD DIED: %r" % e)
            raise

    def take(self):
        return self._ev.is_set()

    def clear(self):
        self._ev.clear()
