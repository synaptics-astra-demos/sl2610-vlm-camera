# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: Copyright © 2026 Synaptics Incorporated.

"""Camera pipeline for run_gui.py --dsi mode.

The board-proven stack from the original vlm_camera demo: plain V4L2 open
with pinned analogue gain, EMA frame smoothing, soft auto-exposure, display
white balance, and the dead-stream policy (reopen every 15 s, sensor i2c
unbind/bind reset after 8 failed reopens). This hardware's V4L2 stream can
die mid-run; that policy is what kept the original viewfinder stable.
"""

import os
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
    """Soft auto-exposure for the manually-configured OV5647 subdevice.

    The sensor runs Manual exposure (open_camera pins analogue_gain); bright
    scenes then saturate the sensor and clipping is irreversible in software.
    This controller watches the raw frame mean and adapts:

      * too bright -> LOWER gain first (sharper than shorter exposure),
        then exposure once gain hits its floor
      * too dark   -> RESTORE gain/exposure, but never above the startup
        (night-tuned) values

    Call .tick(raw_frame_mean) from the capture loop; adaptation is
    rate-limited (~2.5 Hz) with hysteresis so v4l2-ctl does not chatter.
    """

    def __init__(self, subdev, init_gain, init_exp=500, min_gain=16,
                 min_exp=10, target=120.0, period=0.4, follow=0.7,
                 hysteresis=8):
        self.subdev = subdev
        self.max_gain, self.min_gain = init_gain, min_gain
        self.max_exp, self.min_exp = init_exp, min_exp
        self.target = target
        self.period = period
        self.follow = follow
        self.hysteresis = hysteresis
        self.gain, self.exp = float(init_gain), float(init_exp)
        self.applied_gain, self.applied_exp = init_gain, init_exp
        self._t = 0.0

    def _apply(self, ctrl):
        r = subprocess.run(["v4l2-ctl", "-d", self.subdev, "-c", ctrl],
                           capture_output=True, text=True)
        if r.returncode == 0:
            if ctrl.startswith("analogue_gain"):
                self.applied_gain = int(ctrl.split("=")[1])
            else:
                self.applied_exp = int(ctrl.split("=")[1])
        else:
            log("camera: WARNING %s failed: %s" % (ctrl, r.stderr.strip()))

    def tick(self, mean):
        if not self.subdev or mean is None or mean <= 1:
            return
        now = time.time()
        if now - self._t < self.period:
            return
        self._t = now
        ratio = mean / self.target
        if ratio > 1.15:
            if self.gain > self.min_gain + 1:
                desired = max(self.min_gain, self.gain / ratio)
                self.gain += (desired - self.gain) * self.follow
                g = int(round(self.gain))
                if g < self.applied_gain - self.hysteresis:
                    self._apply("analogue_gain=%d" % g)
            if (self.gain <= self.min_gain + 1 and self.exp > self.min_exp + 1
                    and ratio > 1.3):
                desired = max(self.min_exp, self.exp / ratio)
                self.exp += (desired - self.exp) * self.follow
                e = int(round(self.exp))
                if e < self.applied_exp - self.hysteresis:
                    self._apply("exposure=%d" % e)
        elif ratio < 0.6:
            if self.exp < self.max_exp - 1:
                desired = min(self.max_exp, self.exp / ratio)
                self.exp += (desired - self.exp) * self.follow
                e = int(round(self.exp))
                if e > self.applied_exp + self.hysteresis:
                    self._apply("exposure=%d" % e)
            if self.gain < self.max_gain - 1:
                desired = min(self.max_gain, self.gain / ratio)
                self.gain += (desired - self.gain) * self.follow
                g = int(round(self.gain))
                if g > self.applied_gain + self.hysteresis:
                    self._apply("analogue_gain=%d" % g)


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
        self.aex = GainController(self.subdev, gain) if (aexp and self.subdev) else None
        self.wb = WbSmoother(enabled=wb)
        self.capdev = None
        self.grabber = None
        self.retry = 0.0
        self.retry_fails = 0
        self._opened = False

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
            self.aex.tick(float(frame.mean()))
        if frame is None:
            if time.time() >= self.retry:
                self.retry = time.time() + 15
                self._reopen()
            return None, None
        return self.wb(frame), raw

    def close(self):
        self._teardown()
