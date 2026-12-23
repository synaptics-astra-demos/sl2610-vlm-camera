#!/usr/bin/env python3
"""Boot splash: draw the Astra logo on the 2.8" panel before the demo.

The service's ExecStartPre has already stopped weston (the KMS master that
owns the panel at boot) and waited for the DSI connector (card0-DPI-1), so by
the time this runs the panel is the active scanout - the same state the demo's
first frame relies on. We reuse the demo's framebuffer.FrameBuffer so the
open / verify / mmap / orientation handling is byte-for-byte the same as the
working viewfinder path. The logo stays on the glass until the demo's first
frame overwrites it.

Only cv2 + numpy are used (both are guaranteed present in the image venv -
the demo imports them at module level). No PIL: it is not installed.
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))   # .../scene_description/splash
sys.path.insert(0, os.path.dirname(HERE))           # .../scene_description

import cv2                                          # noqa: E402
import numpy as np                                  # noqa: E402
import framebuffer                                  # noqa: E402

LOGICAL_W, LOGICAL_H = 640, 480   # upright user canvas (== FrameBuffer.LOGICAL_*)


def main():
    panel = framebuffer.FrameBuffer()
    if not panel.active:
        print("panel not ready - splash skipped")
        return 0

    logo = cv2.imread(os.path.join(HERE, "logo.png"), cv2.IMREAD_UNCHANGED)
    if logo is None:
        print("logo.png could not be decoded - splash skipped")
        return 1
    if logo.ndim == 2:
        logo = cv2.cvtColor(logo, cv2.COLOR_GRAY2BGRA)
    elif logo.shape[2] == 3:
        logo = cv2.cvtColor(logo, cv2.COLOR_BGR2BGRA)

    # Fit the logo into the canvas, preserving aspect ratio.
    h, w = logo.shape[:2]
    scale = min(LOGICAL_W / float(w), LOGICAL_H / float(h))
    if scale < 1.0:
        logo = cv2.resize(logo, (max(1, int(w * scale)), max(1, int(h * scale))),
                          interpolation=cv2.INTER_AREA)
    h, w = logo.shape[:2]

    # White RGBA canvas; alpha-composite the logo over it, then flatten to
    # an opaque BGR canvas (what FrameBuffer.update wants).
    canvas = np.full((LOGICAL_H, LOGICAL_W, 4), 255, dtype=np.uint8)
    y, x = (LOGICAL_H - h) // 2, (LOGICAL_W - w) // 2
    canvas[y:y + h, x:x + w] = logo
    alpha = canvas[:, :, 3:4].astype(np.float32) / 255.0
    bgr = (canvas[:, :, :3].astype(np.float32) * alpha +
           255.0 * (1.0 - alpha)).astype(np.uint8)

    panel.update(bgr)
    panel.close()
    print("splash drawn to %s" % framebuffer.FrameBuffer.FB_PATH)
    return 0


if __name__ == "__main__":
    sys.exit(main())
