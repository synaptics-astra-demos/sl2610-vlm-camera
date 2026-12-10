# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: Copyright © 2026 Synaptics Incorporated.

"""Run YOLO26n object detection on an image file or a single camera frame."""

import argparse
import json
import os
import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_REPO_ROOT))
# The torq-examples submodule uses bare ``utils.`` imports (as upstream does).
sys.path.insert(0, str(_REPO_ROOT / "torq-examples"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import cv2

from app_utils.camera import Camera, CameraError, resolve_camera_device, rotate_frame
from app_utils.npu import (build_runtime_flags, cleanup_npu_after_inference,
                           setup_npu_for_inference)
from inference import SimpleVMFBInferenceRunner
from setup_models import od_model_dir
from utils.object_detection.postprocess import VARIANTS, postprocess
from utils.object_detection.draw import annotate_frame
from utils.preprocess import preprocess_frame_cv, preprocess_image
from utils.vision import dequantize_out

CAMERA_WIDTH, CAMERA_HEIGHT, CAMERA_FPS = 640, 480, 30  # explicit size: unconstrained,
                                                        # the ISP camera negotiates 4K and fails
SAVE_PATH = "od_capture.jpg"


def parse_args():
    parser = argparse.ArgumentParser(description="Run YOLO26n object detection.")
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--camera-device",
                        help="Take one frame from this camera, e.g. /dev/video0, or 'auto' "
                             "to pick the first camera found (default: auto)")
    source.add_argument("--image", help="Detect in this image file instead of using the camera")
    parser.add_argument("--models", default=None,
                        help="Directory holding the detection model set "
                             "(default: <repo>/models/Synaptics/yolov26n_od)")
    parser.add_argument("--model", default=None,
                        help="VMFB path (default: <models>/yolo26n_npu.vmfb)")
    parser.add_argument("--labels", default=None,
                        help="labels.json path (default: <models>/labels.json)")
    parser.add_argument("--variant", choices=sorted(VARIANTS), default="yolo26n",
                        help="Model head variant (default: %(default)s)")
    parser.add_argument("--rotate", type=int, choices=[0, 90, 180, 270], default=0,
                        help="Rotate the camera frame (degrees clockwise, default: %(default)s)")
    parser.add_argument("--save-image", action="store_true",
                        help="Save the annotated frame to od_capture.jpg")
    parser.add_argument("--tda", choices=["cpu", "dmabuf"], default="cpu",
                        help="Allocator backing Torq device buffers (default: %(default)s); "
                             "dmabuf faults in XRAM with torq_runtime 2.3.0 + this vmfb")
    return parser.parse_args()


def load_labels(labels_path):
    if not labels_path or not Path(labels_path).is_file():
        return {}
    with open(labels_path, encoding="utf-8") as handle:
        data = json.load(handle)
    if "names" in data:
        return {str(key): value for key, value in data["names"].items()}
    return data


def main():
    args = parse_args()
    models_dir = Path(args.models) if args.models else od_model_dir()
    model_path = Path(args.model) if args.model else models_dir / "yolo26n_npu.vmfb"
    if not model_path.is_file():
        print(f"Model not found at {model_path}. Run: python setup_models.py")
        sys.exit(1)
    labels = load_labels(args.labels or (models_dir / "labels.json"))

    if args.image:
        try:
            input_data, pad_info, orig_shape = preprocess_image(args.image)
        except Exception as exc:
            print(exc)
            sys.exit(1)
        frame = cv2.imread(args.image)
    else:
        try:
            device = resolve_camera_device(args.camera_device or "auto")
        except (CameraError, RuntimeError) as exc:
            print(f"ERROR: {exc}")
            sys.exit(1)
        with Camera(device, width=CAMERA_WIDTH, height=CAMERA_HEIGHT, fps=CAMERA_FPS) as camera:
            ok, frame = camera.read()
        if not ok:
            print("ERROR: camera read failed")
            sys.exit(1)
        frame = rotate_frame(frame, args.rotate)
        input_data, pad_info, orig_shape = preprocess_frame_cv(frame)

    setup_npu_for_inference()
    runner = SimpleVMFBInferenceRunner(str(model_path), runtime_flags=build_runtime_flags(args.tda))
    try:
        raw_out = runner.infer(input_data)
        print(f"Inference: {runner.infer_time_ms:.1f} ms")
        variant = VARIANTS[args.variant]
        outputs = dequantize_out(raw_out, variant["out_scale"], variant["out_zp"], int8=True)
        results = postprocess(outputs, orig_shape, pad_info, labels)
        if not results:
            print("No objects detected.")
        for label, conf, box in results:
            print(f"  {label:<15} Conf: {conf:.4f}  Box: {box.astype(int)}")
        if args.save_image:
            annotated, _ = annotate_frame(frame, results)
            cv2.imwrite(SAVE_PATH, annotated)
            print(f"Annotated image saved to {os.path.abspath(SAVE_PATH)}")
    finally:
        cleanup_npu_after_inference()


if __name__ == "__main__":
    main()
