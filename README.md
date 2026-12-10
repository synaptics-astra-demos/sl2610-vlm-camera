# AI-Powered Camera Built with Synaptics Coralboard SL

A reference design for an AI-powered camera built on the **Synaptics Coralboard SL**, with a **2.8" display**. It accompanies the blog post [Build Your Own AI-Powered Camera with Coralboard SL](LINK-TO-COME).

> **Status:** work in progress. A prebuilt Yocto image is published in [Releases](../../releases). The Python application that runs on it will be added to this repo later.

## Overview

This project shows how to turn a Coralboard SL and the camera reference kit into a standalone AI camera. The board captures images, runs AI models on-device, and shows the results on the 2.8" display. No cloud connection is needed for inference.

The demo captures a photo with the camera module, runs the LiquidAI **LFM2-VL-450M** vision-language model on the Coral NPU, and renders the generated scene description on the display. A live viewfinder runs until a capture is taken.

## What you need

- Synaptics Coralboard SL
- The camera reference kit, including the 2.8" display and camera module
- Micro SD card (16 GB or larger)
- A computer to flash the image, with [Balena Etcher](https://etcher.balena.io/) installed

## Hardware setup

1. Connect the 2.8" DSI display and the camera module to the Coralboard SL as described in the kit documentation.
2. Insert the micro SD card (flashed in the next step) into the board.
3. Connect USB-C power. The board boots straight into the demo - no login or serial console is required.

## 1. Flash the prebuilt image

1. Download the latest image from [Releases](../../releases): a file named like
   `astra-media-oobe-sl2619-coralboard.rootfs-<TAG>.wic.zip`.
2. Unzip it - the download contains a single `.wic` disk image. (The zip only exists to reduce the download size; Etcher flashes the `.wic` directly.)
3. Insert the micro SD card into your computer (with an adapter if needed).
4. Open Balena Etcher:
   - **Flash from file** -> select the `.wic` image.
   - **Select target** -> your micro SD card.
   - **Flash!** and wait for validation to complete.
5. Insert the card into the Coralboard SL and power on.

The image boots automatically (no serial console interaction needed). On first boot the demo preloads the NPU models; the viewfinder appears on the display after roughly 20-30 seconds.

## 2. Use the demo

- The **viewfinder** shows the live camera feed on the 2.8" display.
- Press the **capture button** to take a photo; the on-device model generates a scene description and renders it on the display.
- Everything runs locally - the board needs no network connection.

## Setting up the demo on a pre-flashed image

**Prebuilt release image (recommended):** the demo application, Python environment, and models are already baked into the image, and the demo service starts automatically at boot. There is nothing to install - connect the hardware and power on (see [Hardware setup](#hardware-setup)).

**Stock Astra SL image (without the demo):** the application lives in the image at `/home/root/sl2610-vlm-camera` and is started by `scene-description.service`. To reproduce the release image's demo setup on a stock image:

1. Copy (or `git clone`) this repository to the board's `/home/root`.
2. Install the Python dependencies into a virtual environment (the `wheelhouse/` directory carries the pinned aarch64 wheels, including `torq-runtime` and `ml_dtypes`):
   ```sh
   python3 -m venv /home/root/sl2610-vlm-camera/.venv
   /home/root/sl2610-vlm-camera/.venv/bin/pip install --no-index \
       --find-links /home/root/sl2610-vlm-camera/wheelhouse \
       -r /home/root/sl2610-vlm-camera/requirements.txt
   ```
3. Place the LFM2-VL-450M model set under `/home/root/sl2610-vlm-camera/models/` (the engine resolves it at `models/Synaptics/LiquidAI-LFM2-VL-450M/`).
4. Enable and start the demo service:
   ```sh
   systemctl enable --now scene-description.service
   ```

> The exact paths and wheel list will be finalized when the application code lands in this repo.

## Repository contents

| Path | Description |
| --- | --- |
| `README.md` | This file |
| `requirements.txt` | Python dependencies for the demo (all wheels bundled in `wheelhouse/`) |
| `scene_description/` | The demo application: `run_gui.py` (viewfinder, capture button flow, caption rendering on the 2.8" DSI panel), `run_cli.py` (headless runner), camera/display/button drivers, `setup_demo.py` (model download), `display/` (systemd units + weston config), `overlay/` (panel device-tree overlay for stock images), `tools/uboot_env.py` (u-boot env provisioning) |
| `object_detection/` | Sibling demo: live YOLO26n object detection on the camera feed (bounding boxes on the 2.8" DSI panel or a Qt window), `run_cli.py` one-shot runner, `setup_models.py` (model download from `Synaptics/yolov26n_od`), `CUSTOM_APPS.md` (custom-app guide: what the image holds at boot, how to take it over, how to package your own service) |
| `app_utils/` | Shared helpers used by the demo: camera, display, NPU setup, model paths, dependency checking |
| `app_utils/torq_examples/LiquidAI/LiquidAI-LFM2-VL-450M/` | The LFM2-VL-450M engine (Torq/NPU runtime wrapper, inference CLI, model setup) - model weights are NOT included; fetch them with `scene_description/setup_demo.py` |
| `app_utils/torq_examples/utils/object_detection/` | Vendored YOLO detection helpers (postprocess, annotation, per-variant int8 dequant scales) from torq-examples |
| `app_utils/torq_examples/utils/` | Engine utilities: model download, dependency checks, NPU frequency control, runtime flags, logging |
| `wheelhouse/` | Pinned aarch64 / Python 3.12 wheels for fully offline installation (including the vendor `torq-runtime`) |

## Troubleshooting

- **No display output:** check the display cable seating, then look at `/home/root/run_gui.log` (via `adb` or a serial console) for the application state.
- **Board does not boot from the card:** connect a USB-to-serial adapter (115200 baud) and check the boot log; older images may require typing `bootmmc` at the u-boot prompt.
- **Logs and shell access:** `adb` is available over USB on the released images; the demo service is `scene-description.service` (`systemctl status scene-description`).

## Documentation

- Blog post: Build Your Own AI-Powered Camera with Coralboard SL (LINK-TO-COME)
