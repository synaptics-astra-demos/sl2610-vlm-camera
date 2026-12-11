"""framebuffer.py - Waveshare 2.8" panel driver, as a small library.

The glass is 480x640 portrait (XRGB8888, 32 bpp, via /dev/fb0). The demo
works in a 640x480 landscape "logical" canvas; update() performs the
rotation to the physical frame.

Usage:

    panel = FrameBuffer()
    panel.show_frame(panel.camera_frame(raw_bgr))    # fast full-frame path
    canvas = panel.canvas()                          # fresh logical canvas
    cv2.putText(canvas, "hello", (10, 30),
                cv2.FONT_HERSHEY_SIMPLEX, 1.0, (255, 255, 255), 2)
    panel.update(canvas)                             # commit to the glass
    panel.close()

Everything display-specific (fb0 open/verify/mmap, tty cursor quieting,
frame packing, orientation) lives here so other demos can reuse it;
layout decisions (bars, boxes, caption strips) belong in the demo.
"""

import os
import subprocess
from pathlib import Path

import cv2
import numpy as np


class FrameBuffer:
    PHYS_W, PHYS_H = 480, 640          # fb0 orientation (portrait glass)
    LOGICAL_W, LOGICAL_H = 640, 480    # demo canvas orientation (landscape)
    FB_PATH = "/dev/fb0"
    SYSFS = "/sys/class/graphics/fb0"

    def __init__(self, fb_path=FB_PATH, quiet_ttys=True, log=print):
        # Panel-optional: if fb0 is missing or not the expected 2.8" 
        # panel, the demo continues headless (all draw calls become no-ops).
        import mmap as mmapmod
        self.active = False
        self.fd = -1
        self.buf = None
        try:
            self.fd = os.open(fb_path, os.O_RDWR)
            # geometry from sysfs (this DRM fbdev leaves the ioctl fields 0)
            def rd(p):
                return Path(self.SYSFS + "/" + p).read_text().strip()
            bpp = int(rd("bits_per_pixel"))
            self.vw, self.vh = (int(x) for x in rd("virtual_size").split(","))
            self.stride = int(rd("stride"))
            log("fb0: %dx%d virtual %dx%d stride %d @ %d bpp"
                % (self.vw, self.vh, self.vw, self.vh, self.stride, bpp))
            if (self.vw, self.vh, bpp) != (self.PHYS_W, self.PHYS_H, 32):
                raise RuntimeError("fb0 is %dx%d@%dBpp, expected %dx%d@32"
                                   % (self.vw, self.vh, bpp, self.PHYS_W, self.PHYS_H))
            self.buf = mmapmod.mmap(self.fd, self.stride * self.vh)
            self.active = True
        except Exception:
            if self.fd >= 0:
                os.close(self.fd)
            self.fd = -1
            log("panel was not found - continuing without display")
            return
        if quiet_ttys:
            # fbcon (login prompt on tty1) shares this fb and its blinking
            # cursor punches through our frames: stop the getty + hide ttys
            subprocess.run(["systemctl", "stop", "getty@tty1"],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            for t in range(1, 7):
                try:
                    tf = os.open("/dev/tty%d" % t, os.O_WRONLY)
                    os.write(tf, bytes([27]) + b"[?25l")   # DEC cursor invisible
                    os.close(tf)
                except Exception:
                    pass

    # ------------------------------------------------- fast full-frame path

    def show_frame(self, fb_frame_bgr):
        """Write a full frame already in physical (fb) orientation:
        (PHYS_H, PHYS_W, 3) BGR uint8. XRGB8888 packed as u32 0x00RRGGBB.
        No-op when the panel is absent."""
        if not self.active:
            return
        if fb_frame_bgr.shape[:2] != (self.PHYS_H, self.PHYS_W):
            raise ValueError("show_frame wants (%d,%d), got %s"
                             % (self.PHYS_H, self.PHYS_W, fb_frame_bgr.shape[:2]))
        b, g, r = (fb_frame_bgr[:, :, i].astype(np.uint32) for i in range(3))
        xrgb = ((r << 16) | (g << 8) | b).astype("<u4")
        self.buf[:] = xrgb.tobytes()

    @staticmethod
    def camera_frame(frame_bgr, rotate=0):
        """Raw camera frame (480,640) -> upright landscape view (flip 0) ->
        optional extra rotate (0/90/180/270) -> physical fb orientation
        (640, 480, 3). Non-zero rotates yield portrait, which is stretched
        to fit the landscape frame."""
        w, h = FrameBuffer.PHYS_W, FrameBuffer.PHYS_H
        cw, ch = FrameBuffer.LOGICAL_W, FrameBuffer.LOGICAL_H
        v = cv2.flip(frame_bgr, 0)
        if rotate == 90:
            v = cv2.rotate(v, cv2.ROTATE_90_CLOCKWISE)
        elif rotate == 180:
            v = cv2.rotate(v, cv2.ROTATE_180)
        elif rotate == 270:
            v = cv2.rotate(v, cv2.ROTATE_90_COUNTERCLOCKWISE)
        if v.shape[:2] != (ch, cw):
            v = cv2.resize(v, (cw, ch), interpolation=cv2.INTER_LINEAR)
        return cv2.rotate(v, cv2.ROTATE_90_CLOCKWISE)

    # --------------------------------------------------------- canvas path

    def canvas(self, fill=(0, 0, 0)):
        """Fresh logical (CH, CW, 3) BGR canvas to draw on with cv2, then
        hand to update()."""
        return np.full((self.LOGICAL_H, self.LOGICAL_W, 3), fill, dtype=np.uint8)

    def update(self, canvas_bgr):
        """Commit a logical canvas to the glass (rotates to physical).
        No-op when the panel is absent."""
        if not self.active:
            return
        if canvas_bgr.shape[:2] != (self.LOGICAL_H, self.LOGICAL_W):
            raise ValueError("update wants (%d,%d), got %s"
                             % (self.LOGICAL_H, self.LOGICAL_W, canvas_bgr.shape[:2]))
        # glass 'landscape up' == viewfinder up (flip0(raw) + 90CW), so a
        # logical canvas needs 90CW o 180 == 90CCW to land right-side up
        self.show_frame(cv2.rotate(canvas_bgr, cv2.ROTATE_90_COUNTERCLOCKWISE))

    # ------------------------------------------------ convenience frames

    def not_found(self):
        """Static 'CAMERA NOT FOUND' logical canvas."""
        img = self.canvas(fill=28)
        amber = (60, 190, 255)
        cv2.rectangle(img, (270, 120), (370, 168), amber, 4)
        cv2.circle(img, (320, 144), 22, amber, 4)
        cv2.rectangle(img, (336, 104), (364, 120), amber, -1)

        def centered(text, y, scale, color, thick=2):
            tw = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, scale, thick)[0][0]
            cv2.putText(img, text, ((self.LOGICAL_W - tw) // 2, y),
                        cv2.FONT_HERSHEY_SIMPLEX, scale, color, thick, cv2.LINE_AA)
        centered("CAMERA NOT FOUND", 240, 1.6, amber, 3)
        centered("ov5647 probe failed - reseat ribbon", 320, 0.7, (180, 180, 180), 1)
        return img

    def status(self, big, small=None):
        """Static status logical canvas (e.g. model loading)."""
        img = self.canvas(fill=16)
        tw = cv2.getTextSize(big, cv2.FONT_HERSHEY_SIMPLEX, 1.3, 2)[0][0]
        cv2.putText(img, big, ((self.LOGICAL_W - tw) // 2, 225),
                    cv2.FONT_HERSHEY_SIMPLEX, 1.3, (235, 235, 235), 2, cv2.LINE_AA)
        if small:
            tw = cv2.getTextSize(small, cv2.FONT_HERSHEY_SIMPLEX, 0.6, 1)[0][0]
            cv2.putText(img, small, ((self.LOGICAL_W - tw) // 2, 285),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.6, (150, 150, 150), 1, cv2.LINE_AA)
        return img

    def close(self):
        if self.buf is not None:
            self.buf.close()
        if self.fd >= 0:
            os.close(self.fd)
