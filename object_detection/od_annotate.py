# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: Copyright © 2026 Synaptics Incorporated.

"""Our own box annotation, so orientation compensation lives in the draw step.

The camera frame logic (CaptureCamera + the canvas transforms in run_gui/run_cli)
is fixed and must not be touched: what it hands the panel is correct. Upstream's
`annotate_frame` draws detection-space boxes verbatim; on this camera mount that
comes out upside down relative to the image, so we draw the boxes ourselves
here, with an explicit orientation compensation, and discard upstream's
annotated output.

Pick the compensation once, against the panel:
  none       boxes as detected
  vertical   mirror top-bottom (y -> H - y - h)
  horizontal mirror left-right   (x -> W - x - w)
  rot180     both axes
"""

import cv2

_COMPENSATIONS = {
    "none": None,
    "vertical": lambda x, y, w, h, W, H: (x, H - y - h, w, h),
    "horizontal": lambda x, y, w, h, W, H: (W - x - w, y, w, h),
    "rot180": lambda x, y, w, h, W, H: (W - x - w, H - y - h, w, h),
}

DEFAULT_ORIENT = "vertical"


def annotate(frame, detections, orient=DEFAULT_ORIENT):
    """Draw ``detections`` (upstream postprocess dicts) onto ``frame``.

    Returns a copy of ``frame`` with boxes + labels; box coordinates are mapped
    into frame space through the chosen orientation compensation.
    """
    comp = _COMPENSATIONS.get(orient)
    if comp is None and orient != "none":
        raise ValueError(f"unknown orientation {orient!r}; pick one of {sorted(_COMPENSATIONS)}")
    H, W = frame.shape[:2]
    out = frame.copy()
    for d in detections:
        bb = d["bounding_box"]
        x, y = int(bb["origin"]["x"]), int(bb["origin"]["y"])
        w, h = int(bb["size"]["x"]), int(bb["size"]["y"])
        if comp is not None:
            x, y, w, h = (int(v) for v in comp(x, y, w, h, W, H))
        cv2.rectangle(out, (x, y), (x + w, y + h), (0, 0, 255), 2)
        text = f"{d['label']} {d['confidence']:.2f}"
        ty = y - 8 if y - 8 > 10 else y + 18
        cv2.putText(out, text, (x, ty), cv2.FONT_HERSHEY_SIMPLEX, 0.6,
                    (0, 0, 255), 2, cv2.LINE_AA)
    return out
