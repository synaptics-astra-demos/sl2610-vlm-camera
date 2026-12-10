# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: Copyright © 2026 Synaptics Incorporated.

"""2.8" DSI panel UI drawing for run_gui.py --dsi mode.

Full-screen 640x480 frames with the classic viewfinder look: PHOTO TAKEN
confirmation box, progress bar, and the caption footer band over the
frozen photo. Pure cv2 drawing - no display backend involved.
"""

import cv2
import numpy as np

CW, CH = 640, 480   # logical landscape canvas (the 2.8" panel output)

# caption footer strip
CAPTION_TOP = 330        # strip top while the caption fits in 4 lines
CAPTION_MIN_TOP = 120    # strip top never rises above this (photo keeps rows)
CAPTION_LINE_H = 34
CAPTION_MARGIN = 16
CAPTION_SCALE = 0.72

# "PHOTO TAKEN" confirmation box + progress bar (canvas coords)
BAR = (210, 190, 430, 224)
PHOTO_BOX = (205, 40, 435, 100)


def fit(frame_bgr):
    """Return the frame as exactly (CH, CW, 3), resizing if needed."""
    if frame_bgr.shape[:2] != (CH, CW):
        return cv2.resize(frame_bgr, (CW, CH), interpolation=cv2.INTER_LINEAR)
    return frame_bgr


def status_frame(text, sub=None, fill=16):
    """Plain status frame (e.g. while the model loads)."""
    img = np.full((CH, CW, 3), fill, dtype=np.uint8)
    tw = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, 1.3, 2)[0][0]
    cv2.putText(img, text, ((CW - tw) // 2, 225), cv2.FONT_HERSHEY_SIMPLEX, 1.3,
                (235, 235, 235), 2, cv2.LINE_AA)
    if sub:
        tw = cv2.getTextSize(sub, cv2.FONT_HERSHEY_SIMPLEX, 0.6, 1)[0][0]
        cv2.putText(img, sub, ((CW - tw) // 2, 285), cv2.FONT_HERSHEY_SIMPLEX,
                    0.6, (150, 150, 150), 1, cv2.LINE_AA)
    return img


def draw_bar(canvas, fraction):
    x0, y0, x1, y1 = BAR
    cv2.rectangle(canvas, (x0, y0), (x1, y1), (0, 0, 0), -1)
    cv2.rectangle(canvas, (x0, y0), (x1, y1), (235, 235, 235), 2)
    n = int((x1 - x0 - 10) * max(0, min(1, fraction)))
    if n:
        cv2.rectangle(canvas, (x0 + 5, y0 + 5), (x0 + 5 + n, y1 - 5), (60, 190, 255), -1)


def photo_panel(frame_bgr):
    """Frozen photo (full 640x480 preview frame) + PHOTO TAKEN box.

    The faint side strips mark the parts of the frame that are NOT sent to
    the VLM: the model sees the center CH x CH crop (the left/right
    (CW - CH) / 2 pixels are cropped out).
    """
    canvas = fit(frame_bgr).copy()
    m = (CW - CH) // 2
    if m > 0:
        canvas[:, :m] = (canvas[:, :m].astype(np.float32) * .55).astype(np.uint8)
        canvas[:, CW - m:] = (canvas[:, CW - m:].astype(np.float32) * .55).astype(np.uint8)
    cv2.rectangle(canvas, (PHOTO_BOX[0], PHOTO_BOX[1]), (PHOTO_BOX[2], PHOTO_BOX[3]), (0, 0, 0), -1)
    cv2.rectangle(canvas, (PHOTO_BOX[0], PHOTO_BOX[1]), (PHOTO_BOX[2], PHOTO_BOX[3]), (235, 235, 235), 2)
    cv2.putText(canvas, "PHOTO TAKEN", (232, 82), cv2.FONT_HERSHEY_SIMPLEX,
                0.8, (255, 255, 255), 2, cv2.LINE_AA)
    return canvas


def wrap_pixels(text, max_width, scale, thickness=2):
    lines, line = [], ""
    for word in text.split():
        candidate = (line + " " + word).strip()
        w = cv2.getTextSize(candidate, cv2.FONT_HERSHEY_SIMPLEX, scale, thickness)[0][0]
        if line and w > max_width:
            lines.append(line)
            line = word
        else:
            line = candidate
    if line:
        lines.append(line)
    return lines


def caption_layout(text):
    """Wrap the caption and pick the band top (grows upward past 4 lines)."""
    lines = wrap_pixels(text, CW - 2 * CAPTION_MARGIN, CAPTION_SCALE, 2)
    band_top = max(CAPTION_MIN_TOP,
                   CAPTION_TOP - max(0, len(lines) - 4) * CAPTION_LINE_H)
    max_lines = (CH - 30 - (band_top + 28)) // CAPTION_LINE_H + 1
    return lines[:max_lines], band_top


def draw_caption(base, text, path=""):
    """Caption footer band over a frozen photo base frame. Returns a new frame."""
    canvas = base.copy()
    lines, band_top = caption_layout(text)
    if band_top < CAPTION_TOP:
        canvas[band_top:, :] = 0
    else:
        overlay = canvas.copy()
        cv2.rectangle(overlay, (0, CAPTION_TOP), (CW - 1, CH - 1), (0, 0, 0), -1)
        cv2.addWeighted(overlay, .78, canvas, .22, 0, canvas)
    for i, line in enumerate(lines):
        cv2.putText(canvas, line, (CAPTION_MARGIN, band_top + 34 + i * CAPTION_LINE_H),
                    cv2.FONT_HERSHEY_SIMPLEX, CAPTION_SCALE, (255, 255, 255), 2, cv2.LINE_AA)
    if path:
        tw = cv2.getTextSize(path, cv2.FONT_HERSHEY_SIMPLEX, 0.4, 1)[0][0]
        cv2.putText(canvas, path, (CW - tw - 14, CH - 12), cv2.FONT_HERSHEY_SIMPLEX,
                    0.4, (190, 190, 190), 1, cv2.LINE_AA)
    return canvas
