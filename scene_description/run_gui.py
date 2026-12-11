# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: Copyright © 2026 Synaptics Incorporated.

"""Scene description: capture a photo, then describe it with LiquidAI LFM2-VL-450M on the NPU."""

import argparse
import os
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from app_utils.demo_utils import DependencyChecker, IncompatibleVersionError, MissingRequirementsError

try:
    DependencyChecker(os.path.join(os.path.dirname(__file__), "requirements.txt")).run()
except (MissingRequirementsError, IncompatibleVersionError) as e:
    print(f"{e}\nRun: python setup_demo.py", file=sys.stderr)
    sys.exit(1)

import cv2

from PyQt6.QtWidgets import (QApplication, QWidget, QVBoxLayout, QHBoxLayout,
                              QLabel, QPushButton, QSizePolicy)
from PyQt6.QtCore import Qt, pyqtSignal, QObject, QTimer
from PyQt6.QtGui import QImage, QPixmap

from app_utils.camera import Camera, CameraError, resolve_camera_device, rotate_frame
from app_utils.display import enable_wayland_display
from app_utils.npu import cleanup_npu_after_inference, setup_npu_for_inference

# The LFM2-VL-450M demo lives under torq-examples/LiquidAI/LiquidAI-LFM2-VL-450M/,
# a directory whose name contains hyphens, so it isn't importable as a regular package.
# Add its src/ dir (for the LFM2VL engine) and its own dir (for the model-refresh helper) to
# sys.path directly instead, same as that demo's own src/infer.py does.
_LFM2VL_DIR = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..",
    "torq-examples", "LiquidAI", "LiquidAI-LFM2-VL-450M",
)
sys.path.insert(0, os.path.join(_LFM2VL_DIR, "src"))
sys.path.insert(0, _LFM2VL_DIR)

from lfm2vl import LFM2VL
from setup_demo import ensure_lfm2vl_int8_models

ORIENTATION = "portrait" # or "landscape"

if ORIENTATION == "portrait":
    WINDOW_W = 480 - 6
    WINDOW_H = 800 - 33
else:
    WINDOW_W = 800
    WINDOW_H = 380

DEFAULT_MODELS_DIR = "../models/Synaptics/LiquidAI-LFM2-VL-450M/"
DEFAULT_PROMPT = "Describe this image in two sentences."

# Coralboard physical capture button (wired on both panel mounts)
GPIO_BUTTON = "gpiochip5:10"
CAPTURE_IMAGE_PATH = "scene_capture.jpg"
VISION_INPUT_SIZE = 256  # the vision encoder is a static 256-patch (16x16) shape, so the
                          # image is center-cropped and resized to 256x256 before encoding
                          # (see LiquidAI-LFM2-VL-450M/README.md).
PREVIEW_FPS = 15
CAMERA_WIDTH, CAMERA_HEIGHT, CAMERA_FPS = 640, 480, 30  # an explicit size is required: left
                                                        # unconstrained, the ISP camera negotiates
                                                        # 4K and fails to open
CAPTURE_HOLD_SECONDS = 10


class Signals(QObject):
    update_image = pyqtSignal(object)  # BGR numpy frame
    update_description = pyqtSignal(str)
    set_button_enabled = pyqtSignal(bool)
    update_stage = pyqtSignal(str)      # pipeline stage text for the status line
    inference_finished = pyqtSignal()   # stop the dot animation, hide the status line
    button_pressed = pyqtSignal()       # physical button (see --button)


def _center_crop_square(frame):
    """Crop ``frame`` to a centered square, using the shorter side as edge length."""
    h, w = frame.shape[:2]
    side = min(h, w)
    y0 = (h - side) // 2
    x0 = (w - side) // 2
    return frame[y0:y0 + side, x0:x0 + side]


def load_vl(models_dir):
    """Load the LFM2-VL-450M (W8, all-NPU) model set once; the handle is reused for every capture."""
    return LFM2VL(str(models_dir))


class CameraApp(QWidget):
    def __init__(self, camera, models_dir, prompt, rotate=0, window_size=None, panel_mode=False, framebuffer=None):
        super().__init__()
        self._window_size = window_size
        self._button = None
        self._panel_mode = panel_mode
        self._capturing = False
        self.camera = camera
        self.rotate = rotate
        self.models_dir = models_dir
        self.prompt = prompt
        self.signals = Signals()
        self._running = True
        self._vl = None  # loaded lazily on the first capture, then reused
        self._vl_lock = threading.Lock()  # the engine is single-flow: one inference at a time
        self._frozen = False
        self._last_frame = None
        self._last_display = None
        self._frozen_base = None
        self._init_ui()
        self.signals.update_image.connect(self._show_image)
        if not self._panel_mode:
            self.signals.update_description.connect(self.description_label.setText)
            self.signals.set_button_enabled.connect(self.capture_btn.setEnabled)
            self.signals.update_stage.connect(self._set_stage)
            self.signals.inference_finished.connect(self._on_inference_finished)

        # Cycling "..." animation for the status line — driven on the GUI thread;
        # the worker thread only ever moves the stage text via signals.
        self._stage_text = ""
        self._dots_phase = 0
        self._dots_timer = QTimer(self)
        self._dots_timer.setInterval(350)
        self._dots_timer.timeout.connect(self._tick_dots)

        # Preload the model BEFORE the camera starts: when the NPU dmabuf
        # allocation overlaps the ISP's CMA buffers the two collide and the
        # kernel OOM-kills the process (verified on the 2GB SL board).
        if panel_mode:
            threading.Thread(target=self._preload_model, daemon=True).start()

        self._preview_thread = threading.Thread(target=self._preview_loop, daemon=True)
        self._preview_thread.start()

        # physical capture button: hardcoded, armed for both displays
        # (on the 7" panel it works in addition to the touch shutter)
        from button import Button
        chip, line = GPIO_BUTTON.split(":")
        try:
            self._button = Button(chip, int(line))
        except OSError as exc:
            self._button = None
            print("button: unavailable (%s) - continuing without physical button" % exc)
        if self._button is not None:
            self.signals.button_pressed.connect(self._on_capture)
            threading.Thread(target=self._button_loop, daemon=True).start()

        if panel_mode:
            # raw-fb panel: the screen is framebuffer, Qt stays offscreen (logic only)
            self._framebuffer = framebuffer
            if self._framebuffer is None:
                import framebuffer as framebuffer_mod
                self._framebuffer = framebuffer_mod.FrameBuffer()
        else:
            self._framebuffer = None


    def _preload_model(self):
        import capture
        with self._vl_lock:
            if self._vl is None:
                self._vl = load_vl(self.models_dir)
                capture.log("model: ready (preloaded)")

    def _init_ui(self):
        self.setWindowTitle("Scene Description — Astra SL2610")
        w, h = self._window_size or (WINDOW_W, WINDOW_H)
        self.resize(w, h)
        if self._panel_mode:
            self.setWindowFlags(Qt.WindowType.FramelessWindowHint)
        self.setStyleSheet("background-color: #000000;")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # Image fills the screen edge-to-edge
        self.image_label = QLabel("Starting camera preview...")
        self.image_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.image_label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.image_label.setStyleSheet("background-color: #000000; color: #444444; font-size: 15px;")
        layout.addWidget(self.image_label)

        if self._panel_mode:
            return  # full-screen viewfinder: no bottom bar, no touch shutter

        # Bottom bar — dark strip like the Android camera controls area
        bottom_bar = QWidget()
        bottom_bar.setFixedHeight(110)
        bottom_bar.setStyleSheet("background-color: #111111;")
        bottom_layout = QHBoxLayout(bottom_bar)
        bottom_layout.setContentsMargins(20, 0, 20, 0)
        bottom_layout.setSpacing(12)

        # Left side — a status line (pipeline stage + animated dots) sits above the
        # description text and is only visible while a capture is being processed.
        text_col = QVBoxLayout()
        text_col.setContentsMargins(0, 0, 0, 0)
        text_col.setSpacing(4)

        self.status_label = QLabel("")
        self.status_label.setVisible(False)
        self.status_label.setStyleSheet(
            "color: #5A9BD4; font-size: 13px; font-family: 'Segoe UI', sans-serif;"
            "background: transparent;"
        )
        text_col.addWidget(self.status_label)

        # Description text — no box, subtle colour
        self.description_label = QLabel("")
        self.description_label.setWordWrap(True)
        self.description_label.setAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
        self.description_label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.description_label.setStyleSheet(
            "color: #AAAAAA; font-size: 15px; font-family: 'Segoe UI', sans-serif;"
            "background: transparent;"
        )
        text_col.addWidget(self.description_label)

        bottom_layout.addLayout(text_col, stretch=1)

        # Circular shutter button — Android-style white ring + white fill
        self.capture_btn = QPushButton()
        self.capture_btn.setFixedSize(80, 80)
        self.capture_btn.setStyleSheet("""
            QPushButton {
                background-color: white;
                border-radius: 40px;
                border: 4px solid #888888;
            }
            QPushButton:disabled {
                background-color: #444444;
                border: 4px solid #333333;
            }
            QPushButton:pressed {
                background-color: #CCCCCC;
                border: 4px solid #666666;
            }
        """)
        self.capture_btn.clicked.connect(self._on_capture)
        bottom_layout.addWidget(self.capture_btn, alignment=Qt.AlignmentFlag.AlignVCenter)

        layout.addWidget(bottom_bar)

    def _on_capture(self):
        if self._panel_mode:
            if self._frozen:
                if self._capturing:
                    return  # inference in flight: ignore
                self._frozen = False  # caption shown: back to the viewfinder
                return
            if self._last_frame is None or self._capturing:
                return
        elif self._frozen or self._last_frame is None:
            return
        if not self._panel_mode:
            self.capture_btn.setEnabled(False)
        self._frozen = True
        self._capturing = True
        if not self._panel_mode:
            self.description_label.setText("")
            self._stage_text = "Preparing photo"
            self._dots_phase = 0
            self.status_label.setText(self._stage_text)
            self.status_label.setVisible(True)
            self._dots_timer.start()
        else:
            import capture
            import panel_ui
            base = self._last_display if self._last_display is not None else self._last_frame
            try:
                # original canvas space: the old demo drew on 90CW(fb-frame) == ROTATE_180(display)
                base = cv2.rotate(base, cv2.ROTATE_180)
                self._frozen_base = panel_ui.photo_panel(base)
            except Exception as exc:
                # a UI bug must never take the process down
                capture.log("capture: panel build ERROR %r" % exc)
                self._frozen_base = base
            panel_ui.draw_bar(self._frozen_base, .03)
            capture.log("capture: photo taken")
            self.signals.update_image.emit(self._frozen_base.copy())
        threading.Thread(target=self._describe_then_resume, args=(self._last_frame,), daemon=True).start()

    def _describe_then_resume(self, frame):
        import panel_ui
        try:
            if self._panel_mode:
                # original demo's model input: horizontal flip of the WB frame
                frame = cv2.flip(frame, 1)
            square = _center_crop_square(frame)
            resized = cv2.resize(square, (VISION_INPUT_SIZE, VISION_INPUT_SIZE), interpolation=cv2.INTER_AREA)
            cv2.imwrite(CAPTURE_IMAGE_PATH, resized)
            if self._panel_mode:
                panel_ui.draw_bar(self._frozen_base, .35)
                self.signals.update_image.emit(self._frozen_base.copy())
            with self._vl_lock:
                if self._vl is None:
                    self.signals.update_stage.emit("Loading model")
                    self._vl = load_vl(self.models_dir)
                self.signals.update_stage.emit("Looking at the image")
                if self._panel_mode:
                    # animate the bar while the encoder runs (the original
                    # demo's progress behavior), then finish it
                    enc_done = threading.Event()
                    def _enc():
                        try:
                            self._vl.encode_image(resized)
                        finally:
                            enc_done.set()
                    threading.Thread(target=_enc, daemon=True).start()
                    t0 = time.time()
                    while not enc_done.wait(0.05):
                        f = min(.98, (time.time() - t0) / 3.0)
                        panel_ui.draw_bar(self._frozen_base, f)
                        self.signals.update_image.emit(self._frozen_base.copy())
                else:
                    self._vl.encode_image(resized)
                if self._panel_mode:
                    panel_ui.draw_bar(self._frozen_base, 1.0)
                    self.signals.update_image.emit(self._frozen_base.copy())
                self.signals.update_stage.emit("Writing description")
                import capture
                capture.log("capture: encoding done, generating description")
                description = ""
                for chunk in self._vl.infer_stream(self.prompt):
                    description += chunk
                    self.signals.update_description.emit(description.strip())
                    if self._panel_mode:
                        self.signals.update_image.emit(panel_ui.draw_caption(
                            self._frozen_base, description.strip(),
                            str(Path(CAPTURE_IMAGE_PATH).resolve())))
            import capture
            capture.log("capture: %s" % (description.strip() or "(no description)"))
            self.signals.update_description.emit(description.strip() or "(no description)")
            if self._panel_mode and not description.strip():
                self.signals.update_image.emit(panel_ui.draw_caption(
                    self._frozen_base, "(no description)", str(Path(CAPTURE_IMAGE_PATH).resolve())))
        except Exception as exc:
            import capture
            capture.log("capture: ERROR %r" % exc)
            self.signals.update_description.emit(f"Error: {exc}")
            if self._panel_mode:
                self.signals.update_image.emit(panel_ui.draw_caption(self._frozen_base, f"Error: {exc}", ""))
        finally:
            self.signals.inference_finished.emit()
            self._capturing = False
        if not self._panel_mode:
            time.sleep(CAPTURE_HOLD_SECONDS)
            self._frozen = False
            self.signals.update_description.emit("")
            self.signals.set_button_enabled.emit(True)
        #  mode holds the caption until the next button press

    def _tick_dots(self):
        self._dots_phase = (self._dots_phase + 1) % 4
        dots = "●" * self._dots_phase + "·" * (3 - self._dots_phase)
        self.status_label.setText(f"{self._stage_text}  {dots}")

    def _set_stage(self, text):
        self._stage_text = text
        self.status_label.setText(text)

    def _on_inference_finished(self):
        self._dots_timer.stop()
        self.status_label.setVisible(False)
        self.status_label.setText("")

    def _button_loop(self):
        while self._running:
            if self._button.take():
                self._button.clear()
                self.signals.button_pressed.emit()
            time.sleep(0.05)

    def _preview_loop(self):
        frame_interval = 1.0 / PREVIEW_FPS
        if self._panel_mode:
            import cv2 as _cv2
            import capture
            import panel_ui
            cam = capture.CaptureCamera(self.camera, width=CAMERA_WIDTH,
                                       height=CAMERA_HEIGHT, gain=512)
            no_cam_shown = False
            cam_fails = 0
            fps_frames = 0
            fps_t0 = time.time()
            iter_t0 = time.time()
            try:
                while self._running:
                    display, raw = cam.read()
                    if display is not None:
                        if no_cam_shown:
                            no_cam_shown = False
                            cam_fails = 0
                        # this camera mount: flip(0) is the upright view
                        frame = rotate_frame(_cv2.flip(display, 0), self.rotate)
                        if not self._frozen:
                            self._last_frame = display   # WB-corrected, like the original demo's model input
                            self._last_display = frame
                            # write straight to the panel with the original demo's
                            # exact transform: logical canvas -> 90CW -> physical fb
                            self._framebuffer.show_frame(_cv2.rotate(frame, _cv2.ROTATE_90_CLOCKWISE))
                    elif not no_cam_shown:
                        # staged message: while the 15 s retry policy is still
                        # young the camera is STARTING, not missing
                        cam_fails += 1
                        if cam_fails >= 10:
                            title, sub = ("CAMERA NOT FOUND",
                                          "ov5647 probe failed - reseat ribbon + reboot")
                        else:
                            title, sub = ("CAMERA STARTING",
                                          "waiting for ov5647 (attempt %d)" % cam_fails)
                        self._framebuffer.update(panel_ui.status_frame(title, sub))
                        no_cam_shown = True
                    fps_frames += 1
                    if fps_frames % 30 == 0:
                        import capture as _dc
                        import panel_ui as _dui
                        _dc.log("viewfinder: %.1f fps on panel (%dx%d full screen)"
                                % (fps_frames / max(0.001, time.time() - fps_t0), _dui.CW, _dui.CH))
                        fps_frames = 0
                        fps_t0 = time.time()
                    # throttle to the 15 fps TARGET (sleep only the remainder),
                    # the same pacing the original demo used
                    elapsed = time.time() - iter_t0
                    if elapsed < frame_interval:
                        time.sleep(frame_interval - elapsed)
                    iter_t0 = time.time()
            except Exception as exc:
                self.signals.update_description.emit(f"Error: {exc}")
            finally:
                cam.close()
            return
        try:
            with Camera(self.camera, width=CAMERA_WIDTH, height=CAMERA_HEIGHT, fps=CAMERA_FPS) as cam:
                for frame in cam.stream():
                    if not self._running:
                        break
                    # Skip updating the display while a captured frame is being held.
                    if not self._frozen:
                        frame = rotate_frame(frame, self.rotate)
                        self._last_frame = frame
                        self.signals.update_image.emit(frame)
                    time.sleep(frame_interval)
        except CameraError as exc:
            self.signals.update_description.emit(f"Error: {exc}")

    def closeEvent(self, event):
        self._running = False
        if self._framebuffer is not None:
            self._framebuffer.close()
        # Release the NPU contexts unless an inference is mid-flight (process exit frees them anyway).
        if self._vl_lock.acquire(blocking=False):
            try:
                if self._vl is not None:
                    self._vl.close()
                    self._vl = None
            finally:
                self._vl_lock.release()
        super().closeEvent(event)

    def _show_image(self, bgr_frame):
        if self._framebuffer is not None:
            # canvas-space frame -> 90CCW -> physical fb (the original
            # demo's write_logical); aligns exactly with the viewfinder
            self._framebuffer.update(bgr_frame)
            return
        h, w = bgr_frame.shape[:2]
        rgb = cv2.cvtColor(bgr_frame, cv2.COLOR_BGR2RGB)
        qimg = QImage(rgb.data, w, h, rgb.strides[0], QImage.Format.Format_RGB888)
        pix = QPixmap.fromImage(qimg).scaled(
            self.image_label.size(), Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
        )
        self.image_label.setPixmap(pix)

def parse_args():
    parser = argparse.ArgumentParser(description="Capture a photo and describe it with LiquidAI LFM2-VL-450M.")
    parser.add_argument("--models", default=DEFAULT_MODELS_DIR, help="Directory holding the LFM2-VL-450M assets (default: %(default)s)")
    parser.add_argument("--prompt", default=DEFAULT_PROMPT, help="Prompt sent to the VLM for each captured photo (default: %(default)s)")
    parser.add_argument("--camera-device", default="auto", help="Camera device, e.g. /dev/video0, or 'auto' to pick the first camera found (default: %(default)s)")
    parser.add_argument("--rotate", type=int, choices=[0, 90, 180, 270], default=0, help="Rotate the camera feed (degrees clockwise, default: %(default)s); use 180 if the camera is mounted upside down")
    parser.add_argument("--no-refresh", action="store_true", help="Skip the model freshness check (offline runs)")
    parser.add_argument("--window-size", help="Window size as WxH, e.g. 640x480 for the 2.8in panel (default: the orientation-specific size)")
    parser.add_argument("--display", choices=["ws-7-inch", "ws-2.8-inch"],
                        default="ws-7-inch",
                        help="target panel: 'ws-7-inch' Waveshare 7in HDMI LCD (default, Wayland/Qt) or 'ws-2.8-inch' Waveshare 2.8in  LCD (full-screen viewfinder, PHOTO TAKEN/caption UI, model preloaded at start)")
    return parser.parse_args()


def _resolve_prompt(value):
    """--prompt accepts either a literal string or a path to a text file."""
    p = Path(value)
    if p.is_file():
        try:
            text = p.read_text(encoding="utf-8").strip()
            if text:
                return text
        except OSError:
            pass
    return value


def main():
    args = parse_args()
    args.panel_mode = args.display == "ws-2.8-inch"
    args.prompt = _resolve_prompt(args.prompt)

    framebuffer_inst = None
    if args.panel_mode:
        # raw-fb panel: no compositor involved (Qt runs headless as logic only).
        # Take over the screen immediately so boot never shows a black panel:
        # the status frame stays up until the first preview frame is drawn.
        # minimal, not offscreen: the image's Qt plugin set has no offscreen,
        # and Qt's default search path misses the Yocto plugin dir
        os.environ["QT_QPA_PLATFORM"] = "minimal"
        os.environ.setdefault("QT_QPA_PLATFORM_PLUGIN_PATH",
                              "/usr/lib/plugins/platforms")
        import capture
        import framebuffer
        import panel_ui
        capture.log("prompt: %r" % args.prompt)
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

    ensure_lfm2vl_int8_models(args.models, refresh=not args.no_refresh)
    if not (Path(args.models) / "config.json").is_file():
        print(f"ERROR: LFM2-VL-450M model set not found in {args.models}. Run: python setup_demo.py")
        sys.exit(1)

    setup_npu_for_inference()

    if not args.panel_mode:
        enable_wayland_display()
        os.environ["WESTON_DISABLE_GBM_MODIFIERS"] = "true"
        os.environ["QT_QPA_PLATFORM"] = "wayland"

    window_size = None
    if args.window_size:
        w, h = args.window_size.lower().split("x")
        window_size = (int(w), int(h))
    if args.panel_mode and window_size is None:
        window_size = (640, 480)

    app = QApplication(sys.argv)
    window = CameraApp(camera, args.models, args.prompt, args.rotate,
                       window_size=window_size, panel_mode=args.panel_mode,
                       framebuffer=framebuffer_inst)
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    try:
        main()
    finally:
        cleanup_npu_after_inference()
