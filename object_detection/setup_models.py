# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: Copyright © 2026 Synaptics Incorporated.

"""Download the YOLO26n object detection model files from HuggingFace.

The model set lives in ``Synaptics/yolov26n_od`` on the Hub; this pulls the NPU
VMFB, its metadata and the class labels into ``<repo>/models/Synaptics/yolov26n_od``.

Usage::

    python setup_models.py
"""

import logging
import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_REPO_ROOT))
# The vendored torq-examples utils use bare ``utils.`` imports (as upstream does).
sys.path.insert(0, str(_REPO_ROOT / "app_utils" / "torq_examples"))

from app_utils.demo_utils import run_demo_setup_cli
from app_utils.paths import MODELS_DIR
from utils.download import download_from_hf

logger = logging.getLogger("object_detection.setup")

HF_REPO = "Synaptics/yolov26n_od"
MODEL_FILES = ("yolo26n_npu.vmfb", "yolo26n_metadata_od.yaml", "labels.json")
MODEL_SUBDIR = Path("Synaptics") / "yolov26n_od"


def od_model_dir():
    """Directory the demo expects the detection model set in."""
    return MODELS_DIR / MODEL_SUBDIR


def download_od_models():
    dest = od_model_dir()
    dest.mkdir(parents=True, exist_ok=True)
    for name in MODEL_FILES:
        download_from_hf(HF_REPO, name, dest)


def setup_object_detection():
    run_demo_setup_cli(
        download_od_models,
        Path(__file__).parent / "requirements.txt",
        logger,
        version_map={"torq.runtime": ">=2.3.0"},
        demo_name="object_detection",
    )


if __name__ == "__main__":
    setup_object_detection()
