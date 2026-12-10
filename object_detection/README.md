# Object Detection (YOLO26n)

Live object detection on the Astra SL2610 camera feed using the NPU-compiled
YOLO26n model from Hugging Face ([`Synaptics/yolov26n_od`](https://huggingface.co/Synaptics/yolov26n_od)).
Sibling of [`scene_description`](../scene_description): same camera/panel plumbing,
but the model draws bounding boxes over what it sees instead of describing a
captured photo.

The detection pipeline (preprocess → NPU inference → dequantize → postprocess →
annotate) follows the `object_detection` example in
[synaptics-torq/torq-examples](https://github.com/synaptics-torq/torq-examples);
the shared math/preprocess/annotation helpers are vendored under
`app_utils/torq_examples/utils/` (including `utils/object_detection/`), and the
inference runner is a thin direct wrapper over `torq.runtime.VMFBInferenceRunner`
(`od_runner.py`).

Building your own application on this image instead of running this one?
See [CUSTOM_APPS.md](CUSTOM_APPS.md): what the shipped image holds at boot, how
to take it over, and how to package your own work as a service — no abstraction,
just the mechanism.

## Setup

From the repo root, with the virtual environment active:

```sh
cd object_detection
python setup_models.py     # downloads yolo26n_npu.vmfb + metadata + labels.json
```

Models land in `<repo>/models/Synaptics/yolov26n_od/`.

## Run

CLI — one frame (camera by default, or an image file):

```sh
python run_cli.py                          # single camera frame
python run_cli.py --image path/to.jpg      # or an image file
python run_cli.py --save-image             # also write od_capture.jpg with boxes
```

GUI — live annotated viewfinder:

```sh
python run_gui.py --display ws-2.8-inch    # Waveshare 2.8in DSI panel (default)
python run_gui.py --display ws-7-inch      # Qt window on a Wayland desktop
```

On the 2.8" panel the physical capture button (gpiochip5:10) saves the current
annotated frame to `/home/root/od_capture.jpg`.

## Layout

```
object_detection/
├── run_cli.py        one-shot detection (camera frame or image)
├── run_gui.py        live annotated viewfinder (DSI panel or Qt window)
├── setup_models.py   model download from Hugging Face
├── od_runner.py      thin VMFB inference runner (single-output models)
├── dsi_panel.py      raw-framebuffer DSI panel driver (shared with scene_description)
├── dsi_ui.py         panel status/overlay drawing helpers (shared with scene_description)
├── dsi_camera.py     camera/logging helpers (shared with scene_description)
├── button.py         GPIO capture button (shared with scene_description)
└── requirements.txt  numpy, opencv-python-headless, Pillow
```

## Notes

- The model head is the fused int8 `1x84x2100` output; per-variant dequantization
  scales live in `app_utils/torq_examples/utils/object_detection/postprocess.py`
  (`VARIANTS`). `--variant yolo26n` is the default and matches `yolo26n_npu.vmfb`.
- YOLO26's one-to-one head saturates int8 confidences near 0.5, so the postprocess
  NMS pass also acts as the required IoU dedupe (see the postprocess docstring).
- Fully offline at runtime once `setup_models.py` has run; nothing contacts the Hub
  during inference.
