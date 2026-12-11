# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: Copyright © 2026 Synaptics Incorporated.

"""Live YOLO26n object detection on the camera feed, shown on the panel.

The viewfinder shows the camera frame with detection boxes drawn over it, at
the rate the NPU can sustain (the camera keeps running underneath). The
physical capture button saves the current annotated frame.
"""

import argparse
import os
import sys
import threading
import time
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_REPO_ROOT))
# The torq-examples submodule uses bare ``utils.`` imports (as upstream does).
sys.path.insert(0, str(_REPO_ROOT / "torq-examples"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from app_utils.demo_utils import (DependencyChecker, IncompatibleVersionError,
                                  MissingRequirementsError)

try:
    DependencyChecker(os.path.join(os.path.dirname(__file__), "requirements.txt")).run()
except (MissingRequirementsError, IncompatibleVersionError) as e:
    print(f"{e}\nRun: python setup_models.py", file=sys.stderr)
    sys.exit(1)

import cv2

from PyQt6.QtWidgets import (QApplication, QLabel, QSizePolicy, QVBoxLayout,
                             QWidget)
from PyQt6.QtCore import Qt, QObject, pyqtSignal
from PyQt6.QtGui import QImage, QPixmap

from app_utils.camera import Camera, CameraError, resolve_camera_device, rotate_frame
from app_utils.npu import (build_runtime_flags, cleanup_npu_after_inference,
                           setup_npu_for_inference)
import od_annotate
from utils.inference import SimpleVMFBInferenceRunner
from utils.object_detection.postprocess import VARIANTS
from setup_models import download_od_models, od_model_dir

import importlib.util as _ilu

def _load_upstream_infer_video():
    """Load torq-examples' object_detection infer_video by path (script dir, not a
    regular package) and take its make_process_fn API: frame -> annotated+detections.
    """
    path = _REPO_ROOT / "torq-examples" / "object_detection" / "src" / "infer_video.py"
    spec = _ilu.spec_from_file_location("torq_od_infer_video", path)
    mod = _ilu.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.make_process_fn


make_process_fn = _load_upstream_infer_video()

ORIENTATION = "portrait"  # or "landscape"
if ORIENTATION == "portrait":
    WINDOW_W = 480 - 6
    WINDOW_H = 800 - 33
else:
    WINDOW_W = 800
    WINDOW_H = 380

# Coralboard physical capture button (wired on both panel mounts)
GPIO_BUTTON = "gpiochip5:10"
SAVE_PATH = "/home/root/od_capture.jpg"
PREVIEW_FPS = 15
DETECT_FPS = 10  # display rate for annotated frames; the NPU sets the real ceiling
CAMERA_WIDTH, CAMERA_HEIGHT, CAMERA_FPS = 640, 480, 30  # explicit size: unconstrained,
                                                        # the ISP camera negotiates 4K and fails


class Signals(QObject):
    update_image = pyqtSignal(object)   # BGR numpy frame (annotated when detections exist)
    update_status = pyqtSignal(str)     # detection summary line (non- displays)


class DetectionApp(QWidget):
    def __init__(self, camera, models_dir, variant, rotate=0, window_size=None,
                 panel_mode=False, framebuffer=None, annotate_orient=None):
        super().__init__()
        self._window_size = window_size
        self._button = None
        self._panel_mode = panel_mode
        self.camera = camera
        self.rotate = rotate
        self.models_dir = models_dir
        self.variant = variant
        self.signals = Signals()
        self._running = True
        self._runner = None
        self._process_fn = None
        self._lock = threading.Lock()  # the NPU is single-flow: one inference at a time
        self._last_frame = None
        self._last_annotated = None
        self._last_display = None
        self.annotate_orient = annotate_orient or od_annotate.DEFAULT_ORIENT
        self._init_ui()
        self.signals.update_image.connect(self._show_image)

        self._preview_thread = threading.Thread(target=self._preview_loop, daemon=True)
        self._preview_thread.start()
        self._detect_thread = threading.Thread(target=self._detect_loop, daemon=True)
        self._detect_thread.start()

        # physical capture button: saves the current annotated frame
        from button import Button
        chip, line = GPIO_BUTTON.split(":")
        try:
            self._button = Button(chip, int(line))
        except OSError as exc:
            self._button = None
            print("button: unavailable (%s) - continuing without physical button" % exc)
        if self._button is not None:
            threading.Thread(target=self._button_loop, daemon=True).start()

        self._framebuffer = framebuffer

    def _init_ui(self):
        self.setWindowTitle("Object Detection — Astra SL2610")
        w, h = self._window_size or (WINDOW_W, WINDOW_H)
        self.resize(w, h)
        if self._panel_mode:
            self.setWindowFlags(Qt.WindowType.FramelessWindowHint)
        self.setStyleSheet("background-color: #000000;")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.image_label = QLabel("Starting camera preview...")
        self.image_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.image_label.setSizePolicy(QSizePolicy.Policy.Expanding,
                                       QSizePolicy.Policy.Expanding)
        self.image_label.setStyleSheet(
            "background-color: #000000; color: #444444; font-size: 15px;")
        layout.addWidget(self.image_label, stretch=1)

        if not self._panel_mode:
            self.status_label = QLabel("")
            self.status_label.setStyleSheet(
                "color: #AAAAAA; font-size: 15px; background-color: #111111;")
            layout.addWidget(self.status_label)
            self.signals.update_status.connect(self.status_label.setText)

    def _ensure_runner(self):
        """Load the detection model once, on first use (NPU is single-flow)."""
        with self._lock:
            if self._runner is None:
                model = self.models_dir / "yolo26n_npu.vmfb"
                if not model.is_file():
                    raise FileNotFoundError(
                        f"Model not found at {model}. Run: python setup_models.py")
                if self._panel_mode:
                    import capture
                    capture.log("model: loading %s" % model.name)
                # cpu allocator: dmabuf faults in XRAM with torq_runtime 2.3.0
                # + this vmfb (see run_cli.py --tda)
                flags = build_runtime_flags("cpu")
                self._runner = SimpleVMFBInferenceRunner(str(model), runtime_flags=flags)
                self._process_fn = make_process_fn(
                    self._runner, self._labels(), VARIANTS[self.variant])
                if self._panel_mode:
                    import capture
                    capture.log("model: ready")
        return self._runner

    def _labels(self):
        import json
        path = self.models_dir / "labels.json"
        if not path.is_file():
            return {}
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
        if "names" in data:
            return {str(key): value for key, value in data["names"].items()}
        return data

    def _detect_loop(self):
        interval = 1.0 / DETECT_FPS
        while self._running:
            frame = self._last_frame
            if frame is None:
                time.sleep(0.05)
                continue
            try:
                self._ensure_runner()
                with self._lock:
                    # this camera mount: flip(0) is the upright view (same as the
                    # scene demo's viewfinder), then the requested rotation
                    if self._panel_mode:
                        canvas = rotate_frame(cv2.flip(frame, 0), self.rotate)
                    else:
                        canvas = rotate_frame(frame, self.rotate)
                    _ann, detections, _ms, log_str = self._process_fn(canvas)
                    # upstream's annotated frame is discarded: its draw step puts
                    # the boxes upside down on this mount; ours compensates
                    annotated = od_annotate.annotate(canvas, detections, self.annotate_orient)
                    summary = log_str or "no objects"
                self._last_annotated = annotated
                self.signals.update_image.emit(annotated.copy())
                self.signals.update_status.emit(summary)
            except Exception as exc:
                if self._panel_mode:
                    import capture
                    capture.log("detect: ERROR %r" % exc)
                self.signals.update_status.emit(f"Error: {exc}")
                time.sleep(1.0)
            time.sleep(interval)

    def _preview_loop(self):
        frame_interval = 1.0 / PREVIEW_FPS
        if self._panel_mode:
            # panels use the capture wrapper: dead-stream policy, WB
            # correction, gain control (same as the scene demo's viewfinder)
            import capture
            cam = capture.CaptureCamera(self.camera, width=CAMERA_WIDTH,
                                       height=CAMERA_HEIGHT, gain=512)
            try:
                while self._running:
                    display, _raw = cam.read()
                    if display is not None:
                        self._last_frame = display
                    else:
                        time.sleep(0.2)
                    time.sleep(frame_interval)
            finally:
                cam.close()
            return
        try:
            with Camera(self.camera, width=CAMERA_WIDTH, height=CAMERA_HEIGHT,
                        fps=CAMERA_FPS) as cam:
                for frame in cam.stream():
                    if not self._running:
                        break
                    self._last_frame = rotate_frame(frame, self.rotate)
        except CameraError as exc:
            self.signals.update_status.emit(f"Error: {exc}")

    def _button_loop(self):
        while self._running:
            if self._button.take():
                self._button.clear()
                annotated = self._last_annotated
                if annotated is not None:
                    cv2.imwrite(SAVE_PATH, annotated)
                    if self._panel_mode:
                        import capture
                        capture.log("capture: saved %s" % SAVE_PATH)
            time.sleep(0.05)

    def closeEvent(self, event):
        self._running = False
        if self._framebuffer is not None:
            self._framebuffer.close()
        super().closeEvent(event)

    def _show_image(self, bgr_frame):
        if self._framebuffer is not None:
            # canvas-space frame -> 90CW -> physical fb (the scene demo's
            # write_logical transform for live frames)
            self._framebuffer.show_frame(cv2.rotate(bgr_frame, cv2.ROTATE_90_CLOCKWISE))
            return
        h, w = bgr_frame.shape[:2]
        rgb = cv2.cvtColor(bgr_frame, cv2.COLOR_BGR2RGB)
        qimg = QImage(rgb.data, w, h, rgb.strides[0], QImage.Format.Format_RGB888)
        pix = QPixmap.fromImage(qimg).scaled(
            self.image_label.size(), Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation)
        self.image_label.setPixmap(pix)


def parse_args():
    parser = argparse.ArgumentParser(
        description="Live YOLO26n object detection shown on the panel.")
    parser.add_argument("--models", default=None,
                        help="Directory holding the detection model set "
                             "(default: <repo>/models/Synaptics/yolov26n_od)")
    parser.add_argument("--variant", choices=sorted(VARIANTS), default="yolo26n",
                        help="Model head variant (default: %(default)s)")
    parser.add_argument("--camera-device", default="auto",
                        help="Camera device, e.g. /dev/video0, or 'auto' (default: %(default)s)")
    parser.add_argument("--rotate", type=int, choices=[0, 90, 180, 270], default=0,
                        help="Rotate the camera feed (degrees clockwise, default: %(default)s)")
    parser.add_argument("--window-size", help="Window size as WxH, e.g. 640x480 "
                        "for the 2.8in panel (default: orientation-specific size)")
    parser.add_argument("--annotate-orient", choices=sorted(od_annotate._COMPENSATIONS),
                        default=od_annotate.DEFAULT_ORIENT,
                        help="box orientation compensation against the panel (default: %(default)s)")
    parser.add_argument("--display", choices=["ws-7-inch", "ws-2.8-inch"],
                        default="ws-2.8-inch",
                        help="target panel: 'ws-2.8-inch' Waveshare 2.8in  LCD "
                             "(default, raw framebuffer) or 'ws-7-inch' Qt window")
    return parser.parse_args()


def main():
    args = parse_args()
    models_dir = Path(args.models) if args.models else od_model_dir()
    panel_mode = args.display == "ws-2.8-inch"

    framebuffer_inst = None
    if panel_mode:
        # raw-fb panel: no compositor involved (Qt runs headless as logic only).
        # minimal, not offscreen: the image's Qt plugin set has no offscreen,
        # and Qt's default search path misses the Yocto plugin dir
        os.environ["QT_QPA_PLATFORM"] = "minimal"
        os.environ.setdefault("QT_QPA_PLATFORM_PLUGIN_PATH",
                              "/usr/lib/plugins/platforms")
        import capture
        import framebuffer
        import panel_ui
        framebuffer_inst = framebuffer.FrameBuffer()
        framebuffer_inst.update(panel_ui.status_frame("STARTING", "loading model and camera"))

    try:
        camera = resolve_camera_device(args.camera_device)
    except CameraError as exc:
        print(f"ERROR: {exc}")
        if framebuffer_inst is not None:
            import panel_ui
            framebuffer_inst.update(panel_ui.status_frame("CAMERA NOT FOUND", str(exc)))
        sys.exit(1)
    print(f"Camera: {camera}")

    if not (models_dir / "yolo26n_npu.vmfb").is_file():
        print(f"Model set not found in {models_dir}; downloading...")
        download_od_models()

    setup_npu_for_inference()

    if not panel_mode:
        from app_utils.display import enable_wayland_display
        enable_wayland_display()
        os.environ["WESTON_DISABLE_GBM_MODIFIERS"] = "true"
        os.environ["QT_QPA_PLATFORM"] = "wayland"

    window_size = None
    if args.window_size:
        w, h = args.window_size.lower().split("x")
        window_size = (int(w), int(h))
    if panel_mode and window_size is None:
        window_size = (640, 480)

    app = QApplication(sys.argv)
    window = DetectionApp(camera, models_dir, args.variant, args.rotate,
                          window_size=window_size, panel_mode=panel_mode, framebuffer=framebuffer_inst,
                          annotate_orient=args.annotate_orient)
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    try:
        main()
    finally:
        cleanup_npu_after_inference()
