#!/usr/bin/env python3
"""Early splash: draw the logo to the panel framebuffer once, early.

Runs before scene-description.service takes the panel; the logo stays on the
glass until the demo's first viewfinder frame overwrites it. Orientation
matches the demo's panel path: the canvas is 640x480 (upright for the user)
and the physical fb is 480x640, written rotated 90 deg clockwise.
"""

import os
import sys

from PIL import Image

FB = "/dev/fb0"
LOGO = os.path.join(os.path.dirname(os.path.abspath(__file__)), "logo.png")
CANVAS = (640, 480)  # upright user-space canvas; fb gets it rotated 90 CW


def main():
    logo = Image.open(LOGO).convert("RGBA")
    canvas = Image.new("RGBA", CANVAS, (255, 255, 255, 255))
    logo.thumbnail((CANVAS[0], CANVAS[1]), Image.LANCZOS)
    canvas.paste(logo, ((CANVAS[0] - logo.width) // 2,
                        (CANVAS[1] - logo.height) // 2), logo)
    fb_img = canvas.transpose(Image.ROTATE_270)  # 90 CW -> 480x640
    rgb = fb_img.convert("RGB").tobytes()
    with open(FB, "wb") as fb:
        fb.write(rgb)
    print("splash drawn to %s (%dx%d)" % (FB, fb_img.width, fb_img.height))


if __name__ == "__main__":
    sys.exit(main())
