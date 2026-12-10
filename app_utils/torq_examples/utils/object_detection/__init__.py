# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: Copyright © 2026 Synaptics Incorporated.

"""Object detection helpers (YOLOv8/YOLO26 style fused int8 detection head).

Trimmed from torq-examples' ``utils/object_detection``: the demo only needs the
detection postprocessing and annotation, not the video/camera/display pipeline
machinery the upstream package re-exports.
"""

from .draw import annotate_frame, render_annotated_image
from .postprocess import VARIANTS, postprocess

# Shared utilities re-exported for convenience
from utils.vision import dequantize_out
from utils.preprocess import preprocess_frame_cv, preprocess_image

__all__ = [
    "VARIANTS",
    "annotate_frame",
    "dequantize_out",
    "postprocess",
    "preprocess_frame_cv",
    "preprocess_image",
    "render_annotated_image",
]
