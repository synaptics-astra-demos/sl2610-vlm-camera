# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: Copyright © 2026 Synaptics Incorporated.

"""Camera pipeline for run_gui.py panel mode.

The board-proven stack from the original vlm_camera demo: plain V4L2 open
with pinned analogue gain, EMA frame smoothing, soft auto-exposure, display
white balance, and the dead-stream policy (reopen every 15 s, sensor i2c
unbind/bind reset after 8 failed reopens). This hardware's V4L2 stream can
die mid-run; that policy is what kept the original viewfinder stable.
"""

import os
import re
import subprocess
import threading
import time

import numpy as np

from app_utils.camera import find_sensor_subdev


def log(msg):
    t = time.time()
    print(time.strftime("%H:%M:%S", time.localtime(t)) + ".%03d " % int((t % 1) * 1000) + msg, flush=True)
    try:
        os.fsync(1)
    except OSError:
        pass


# ---------------------------------------------------------------- camera --

def open_camera(dev, width, height, subdev, gain):
    """Returns the capture device, or None if the camera is unavailable
    (node missing, or no frame within ~1.5 s - e.g. ov5647 probe failed)."""
    import cv2
    cap = cv2.VideoCapture(dev, cv2.CAP_V4L2)
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, width)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
    if not cap.isOpened():
        cap.release()
        return None
    if subdev and gain is not None:
        r = subprocess.run(["v4l2-ctl", "-d", subdev, "-c",
                            "analogue_gain=%d" % gain],
                           capture_output=True, text=True)
        if r.returncode == 0:
            print("camera: analogue_gain=%d on %s" % (gain, subdev))
        else:
            print("camera: WARNING gain set failed: %s" % r.stderr.strip())
    ok = False
    for _ in range(15):            # sensor may need a few reads to stream
        r, _f = cap.read()
        if r:
            ok = True
            break
        time.sleep(0.1)
    if not ok:
        cap.release()
        return None
    return cap


class Grabber:
    """Background thread keeping the latest frame, EMA-smoothed against the
    previous one (halves sensor noise variance for a static scene). Never
    stops on a failed read - the stale-frame policy handles dead streams."""

    def __init__(self, cap, smooth=True):
        self._cap = cap
        self._lock = threading.Lock()
        self._frame = None
        self._ema = None
        self._smooth = smooth
        self._stop = False
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _run(self):
        while not self._stop:
            ok, frame = self._cap.read()
            if not ok:
                time.sleep(0.05)
                continue
            if self._smooth:
                ema = self._ema
                if ema is not None:
                    frame = ((ema.astype(np.uint16) + frame) >> 1
                             ).astype(np.uint8)
                self._ema = frame
            with self._lock:
                self._frame = frame

    def read(self):
        with self._lock:
            return None if self._frame is None else self._frame.copy()

    def stop(self):
        self._stop = True
        self._thread.join(timeout=1.0)


class FreshGrabber(Grabber):
    """Grabber + last_ok timestamp (dead-stream detection)."""

    def __init__(self, cap):
        super().__init__(cap)
        self.last_ok = time.time()

    def _run(self):
        while not self._stop:
            ok, frame = self._cap.read()
            if not ok:
                time.sleep(0.05)
                continue
            with self._lock:
                self._frame = frame
            self.last_ok = time.time()


class WbSmoother:
    """IIR-smoothed gray-world white balance for the display path."""

    def __init__(self, smooth=0.85, enabled=True):
        self.enabled = enabled
        self.smooth = smooth
        self.gains = None

    def __call__(self, frame_bgr):
        if not self.enabled:
            return frame_bgr
        import cv2
        small = cv2.resize(frame_bgr, (64, 48), interpolation=cv2.INTER_AREA)
        means = small.reshape(-1, 3).mean(axis=0)
        if means.min() < 8.0:
            return frame_bgr
        inst = np.clip(means.mean() / means, 0.5, 2.0)
        self.gains = inst if self.gains is None \
            else self.smooth * self.gains + (1 - self.smooth) * inst
        return (frame_bgr.astype(np.float32) * self.gains[None, None, :]).clip(0, 255).astype(np.uint8)


class GainController:
    """Clip-aware soft auto-exposure for the manually-configured OV5647
    subdevice.

    The sensor runs in Manual mode (auto_exposure=1) across the full driver
    range: exposure 4..1000, analogue_gain 16..1023. The controller tracks
    the sensor's ACTUAL state - it reads current exposure/gain from the
    driver at init and after every camera (re)open (resync()) - so a
    dead-stream reopen or i2c reset can never desync the loop.

    Strategy (measured on the board; the sensor responds ~linearly to
    exposure while unclipped). Every move is capped at 2x per tick (4 Hz)
    so the panel eases into the new exposure instead of snapping:

      * deep whiteout (>=70% of pixels clipped) -> halve the exposure
        every tick until the highlights are back; gain is halved only once
        exposure is at its floor
      * near the clip boundary (>=40%) -> gentler ~1.5x steps so the loop
        lands on the equilibrium instead of overshooting and "breathing"
      * clipped and bright (mean > 150) -> step exposure down ~1.25x
      * unclipped but too bright (mean > 150) -> step exposure towards
        target
      * too dark (mean < 90, clip < 25%) -> restore exposure at up to 2x
        per tick; if exposure is already maxed, restore gain the same way,
        but never above the startup (night-tuned) gain ceiling. A
        dark-on-average frame is brightened even with clipped hotspots -
        exposing for the room and letting the window clip is the right
        viewfinder behaviour
      * clipped hotspots in an otherwise well-exposed scene (window in the
        background, mean inside the deadband) -> hold; a viewfinder cannot
        expose for the window and the room at once

    Every tick decides from the sensor's ACTUAL exposure/gain, read from
    the driver - external writes (stream reconfiguration, driver resets,
    manual v4l2-ctl) can move the sensor at any time, and the loop must
    notice on the next tick instead of trusting a stale belief.

    A bright-window whiteout therefore clears in ~1 s of gradual 2x steps
    instead of the old multi-second gain-bleed that left the exposure
    pinned at its 1000 maximum.
    """

    MIN_EXP, MAX_EXP = 4, 1000      # driver range (v4l2-ctl -l)
    MIN_GAIN = 16                   # driver gain floor
    CLIP = 248                      # per-pixel saturation threshold
    TARGET = 120.0
    BAND_LO, BAND_HI = 90.0, 150.0  # deadband: no action inside

    def __init__(self, subdev, init_gain, period=0.25):
        self.subdev = subdev
        self.gain_cap = init_gain   # night-tuned ceiling, never exceeded
        self.period = period
        self.e, self.g = self.MAX_EXP, self.gain_cap
        self.e, self.g = self._read()
        self._t = 0.0

    def _read(self):
        try:
            r = subprocess.run(["v4l2-ctl", "-d", self.subdev, "-C",
                                "exposure,analogue_gain"],
                               capture_output=True, text=True, timeout=2)
            m = dict(re.findall(r"(\w+):\s*(\d+)", r.stdout))
            e = min(max(int(m["exposure"]), self.MIN_EXP), self.MAX_EXP)
            g = min(max(int(m["analogue_gain"]), self.MIN_GAIN), 1023)
            return e, g
        except Exception:
            return self.e, self.g

    def resync(self):
        """Re-track the actual sensor state (call after (re)open)."""
        self.e, self.g = self._read()

    def _apply(self, ne, ng, mean, clip):
        # Relative hysteresis (~1%) against the actual state read this tick:
        # stops re-writing the same value (no chatter) at any point of the
        # range without blocking small-absolute, large-relative steps near
        # the floor (e.g. exposure 4 -> 8).
        if (ne is None or abs(ne - self.e) <= max(1, self.e // 100)) and \
           (ng is None or abs(ng - self.g) <= max(1, self.g // 100)):
            return
        ctrl = []
        if ne is not None and abs(ne - self.e) > max(1, self.e // 100):
            ctrl.append("exposure=%d" % ne)
            self.e = ne
        if ng is not None and abs(ng - self.g) > max(1, self.g // 100):
            ctrl.append("analogue_gain=%d" % ng)
            self.g = ng
        r = subprocess.run(["v4l2-ctl", "-d", self.subdev, "-c",
                            ",".join(ctrl)],
                           capture_output=True, text=True, timeout=2)
        if r.returncode != 0:
            log("camera: WARNING AE apply failed: %s" % r.stderr.strip())
            self.e, self.g = self._read()
        else:
            log("camera: AE exp=%d gain=%d mean=%.0f clip=%.2f"
                % (self.e, self.g, mean, clip))

    def tick(self, frame):
        if not self.subdev or frame is None:
            return
        now = time.time()
        if now - self._t < self.period:
            return
        self._t = now
        mean = float(frame.mean())
        if mean <= 0:
            # all-zero buffer (no real signal); a healthy sensor still
            # shows read noise in darkness, so dark scenes stay reachable
            return
        clip = float((frame.max(axis=2) >= self.CLIP).mean())
        # Decide from the sensor's actual state, not a cached belief.
        e, g = self._read()
        self.e, self.g = e, g

        if clip > 0.7:
            # deep whiteout: halve every tick (the frame is all clipped, so
            # this just takes the white down)
            ne = max(self.MIN_EXP, int(round(e * 0.5)))
            if e <= self.MIN_EXP * 1.2 and g > self.MIN_GAIN:
                ng = max(self.MIN_GAIN, g // 2)
            else:
                ng = None
        elif clip > 0.4:
            # near the clip boundary: gentler steps so we land on the
            # equilibrium instead of overshooting it and breathing
            ne = max(self.MIN_EXP, int(round(e * 0.66)))
            if e <= self.MIN_EXP * 1.2 and g > self.MIN_GAIN:
                ng = max(self.MIN_GAIN, g // 2)
            else:
                ng = None
        elif clip > 0.1 and mean > self.BAND_HI:
            ne = max(self.MIN_EXP, int(round(e * 0.75)))
            ng = None
        elif clip <= 0.1 and mean > self.BAND_HI:
            # unclipped but bright: step towards target (already <=2x/tick)
            ne = max(self.MIN_EXP, int(round(e * (self.TARGET / mean))))
            ng = None
        elif mean < self.BAND_LO and clip < 0.25:
            # dark: restore exposure/gain, max 2x per tick so the frame
            # brightens gradually instead of snapping. A dark-on-average
            # frame needs light regardless of clipped hotspots (exposing
            # for the room and letting the window clip is what a
            # viewfinder should do); only a frame that is dark AND mostly
            # clipped (>25%) is left alone
            step = min(2.0, self.TARGET / mean)
            ne = min(self.MAX_EXP, int(round(e * step)))
            if e >= self.MAX_EXP * 0.98 and g < self.gain_cap:
                ng = min(self.gain_cap, int(round(g * step)))
            else:
                ng = None
        else:
            # well exposed, or clipped hotspots in a fine overall scene
            # (a viewfinder cannot expose for both the window and the room)
            return
        self._apply(ne, ng, mean, clip)


# ------------------------------------------------------------ policy ------

class CaptureCamera:
    """Owns the capture device + grabber and applies the dead-stream policy:

      * no fresh frame for 2.5 s  -> the stream is dead; tear it down
      * reopen every 15 s while no frame arrives
      * after 8 consecutive failed reopens (~2 min) reset the sensor via
        i2c unbind/bind, then keep retrying
    """

    OV5647_I2C = "3-0036"

    def __init__(self, dev, width=640, height=480, gain=512,
                 smooth=True, wb=True, aexp=True):
        self.dev, self.width, self.height = dev, width, height
        self.gain = gain
        self.smooth = smooth
        self.subdev = find_sensor_subdev()
        self.aex_enabled = aexp
        self.aex = None
        self._ensure_aex()
        self.wb = WbSmoother(enabled=wb)
        self.capdev = None
        self.grabber = None
        self.retry = 0.0
        self.retry_fails = 0
        self._opened = False

    def _ensure_aex(self):
        """Create the AE controller, retrying sensor-subdevice discovery if
        the one-shot check at init missed it. A transient v4l2-ctl failure
        at startup must not disable auto-exposure for the whole run - each
        dead-stream reopen gives discovery another chance."""
        if not self.aex_enabled or self.aex is not None:
            return
        if not self.subdev:
            self.subdev = find_sensor_subdev()
        if self.subdev:
            self.aex = GainController(self.subdev, self.gain)
            log("camera: auto-exposure enabled on %s" % self.subdev)

    def _teardown(self):
        if self.grabber:
            self.grabber.stop()
        if self.capdev:
            self.capdev.release()
        self.grabber = self.capdev = None

    def _reopen(self):
        self._teardown()
        capdev = open_camera(self.dev, self.width, self.height,
                             self.subdev, self.gain)
        if capdev is None:
            self.retry_fails += 1
            if self.retry_fails == 8:
                log("camera: 8 failed re-opens - resetting ov5647 (i2c unbind/bind)")
                try:
                    os.system("echo %s > /sys/bus/i2c/drivers/ov5647/unbind" % self.OV5647_I2C)
                    time.sleep(2)
                    os.system("echo %s > /sys/bus/i2c/drivers/ov5647/bind" % self.OV5647_I2C)
                    time.sleep(3)
                    capdev = open_camera(self.dev, self.width, self.height,
                                         self.subdev, self.gain)
                except Exception as e:
                    log("camera reset failed: %r" % e)
        else:
            self.retry_fails = 0
            self.retry = time.time() + 15   # don't re-open again on the first empty reads
        if capdev:
            self.capdev = capdev
            self.grabber = FreshGrabber(capdev)
            self._ensure_aex()
            if self.aex:
                self.aex.resync()
            log("camera: reopened %s" % self.dev)
            return True
        return False

    def read(self):
        """Returns (display_frame, raw_frame) or (None, None)."""
        if not self._opened:
            self._opened = True
            self._reopen()
        if (self.grabber is not None and self.capdev is not None
                and time.time() - self.grabber.last_ok > 2.5):
            log("camera: no frames for %.1f s - stream dead, reopening"
                % (time.time() - self.grabber.last_ok))
            self.retry = 0.0
            self._reopen()
        frame = self.grabber.read() if self.grabber else None
        raw = frame
        if self.aex and frame is not None:
            self.aex.tick(frame)
        if frame is None:
            if time.time() >= self.retry:
                self.retry = time.time() + 15
                self._reopen()
            return None, None
        return self.wb(frame), raw

    def close(self):
        self._teardown()
