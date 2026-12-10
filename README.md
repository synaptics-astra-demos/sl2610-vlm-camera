# AI-Powered Camera Built with Synaptics Coralboard SL

A reference design for an AI-powered camera built on the **Synaptics Coralboard SL**, with a **2.8" display**. It accompanies the blog post [Build Your Own AI-Powered Camera with Coralboard SL](LINK-TO-COME).

> **Status:** work in progress. A prebuilt Yocto image is published in [Releases](../../releases); the application that runs on it lives in this repo (or can be set up from scratch on a stock image - see [3.2](#32-from-scratch)).

## Table of contents

1. [Intro](#1-intro)
2. [Connecting the peripherals](#2-connecting-the-peripherals)
3. [Running the demo](#3-running-the-demo)
   - 3.1 [Pre-built image](#31-pre-built-image)
   - 3.2 [From scratch](#32-from-scratch)
     - 3.2.1 [Intro](#321-intro)
     - 3.2.2 [File structure](#322-file-structure)
     - 3.2.3 [Cloning the repo](#323-cloning-the-repo)
     - 3.2.4 [Panel overlay (dtbo)](#324-panel-overlay-dtbo)
     - 3.2.5 [Installing packages and models](#325-installing-packages-and-models)
     - 3.2.6 [Creating the service (auto-start)](#326-creating-the-service-auto-start)
     - 3.2.7 [Reverting our changes](#327-reverting-our-changes)
4. [User guide](#4-user-guide)
   - 4.1 [Scene description demo](#41-scene-description-demo)
   - 4.2 [Object detection demo (YOLO26n)](#42-object-detection-demo-yolo26n)
   - 4.3 [Running your own app](#43-running-your-own-app)
   - 4.4 [Troubleshooting](#44-troubleshooting)

## 1. Intro

This project shows how to turn a Coralboard SL and the camera reference kit into a standalone AI camera. The board captures images, runs AI models on-device, and shows the results on the 2.8" display. No cloud connection is needed for inference.

The demo captures a photo with the camera module, runs the LiquidAI **LFM2-VL-450M** vision-language model on the Coral NPU, and renders the generated scene description on the display. A live viewfinder runs until a capture is taken. The VLM is just one demo: you can deploy your own model using the [torq
compiler](https://developer.synaptics.com/docs/tutorials/torq/introduction). For
example, see the [object detection demo](#42-object-detection-demo-yolo26n) to see
how you can deploy an object detection model (YOLO26n) on the same camera.

## 2. Connecting the peripherals

First time with the board? Start with the [Coralboard SL get-started
guide](https://developer.synaptics.com/docs/developer-kits/coralboard/sl/get-started).

**What you need:**

- Synaptics Coralboard SL
- The camera reference kit, including the 2.8" display and camera module

**Setup:**

1. Connect the 2.8" DSI display ([how to attach the MIPI DSI display](https://developer.synaptics.com/docs/developer-kits/coralboard/sl/user-guide#attach-mipi-dsi-display-optional)) and the camera module to the Coralboard SL as described in the kit documentation. Pinouts and GPIO details are in the [datasheet](https://developer.synaptics.com/docs/developer-kits/coralboard/sl/datasheet).
2. Connect USB-C power. On the prebuilt image the board boots straight into the demo - no login or serial console is required.

## 3. Running the demo

### 3.1 Pre-built image

1. Download the latest image from [Releases](../../releases). To prepare the
   image for the SD card, see the [get-started guide](https://developer.synaptics.com/docs/developer-kits/coralboard/sl/get-started#2-prepare-the-image-for-the-sd-card).
2. Insert the micro SD card into your computer (with an adapter if needed).
3. Open Balena Etcher:
   - **Flash from file** -> select the downloaded image (Etcher flashes the
     `.wic.zip` download directly - no unzipping needed).
   - **Select target** -> your micro SD card.
   - **Flash!** and wait for validation to complete.
4. Insert the card into the Coralboard SL and power on.

The image boots automatically (no serial console interaction needed). On first boot the demo preloads the NPU models; the viewfinder appears on the display after roughly 20-30 seconds. Everything - application, Python environment, models - is baked in; the demo service starts at boot. There is nothing to install.

### 3.2 From scratch

#### 3.2.1 Intro

This path starts from a stock Astra SL image. This assumes you already have
the stock image and are familiar with Coral. If you're brand new to Coral, we
recommend you read the [Getting started](https://developer.synaptics.com/docs/developer-kits/coralboard/sl/get-started) guide before following
these instructions; the [user guide](https://developer.synaptics.com/docs/developer-kits/coralboard/sl/user-guide)
covers the board in more detail. These steps assume an image is already
running on the board, `adb` is installed on your computer, and the board can
reach the internet.

There are 4 steps to run the demo on a stock Coralboard:

1. [Clone the repo](#323-cloning-the-repo)
2. [Set up the panel](#324-panel-overlay-dtbo)
3. [Install packages and download the models](#325-installing-packages-and-models)
4. [Create a service that runs the demo automatically on startup](#326-creating-the-service-auto-start)

The panel switch alone needs no image hosting and no rebuild: the v2.7.0+
kernel enables `fw_setenv` support, so pointing the stock image at the 2.8"
panel is copy the `.dtbo`, set the env, power-cycle ([3.2.4](#324-panel-overlay-dtbo)).

#### 3.2.2 File structure

| Path | Description |
| --- | --- |
| `README.md` | This file |
| `requirements.txt` | Python dependencies for the demo (pre-installed in the image venv, or pip-installed from scratch - see [3.2.5](#325-installing-packages-and-models)) |
| `scene_description/` | The demo application: `run_gui.py` (viewfinder, capture button flow, caption rendering on the 2.8" DSI panel), `run_cli.py` (headless runner), camera/display/button drivers, `setup_demo.py` (model download), `display/` (systemd units + weston config), `overlay/` (panel device-tree overlay for stock images) |
| `object_detection/` | Sibling demo: live YOLO26n object detection on the camera feed (bounding boxes on the 2.8" DSI panel or a Qt window), `run_cli.py` one-shot runner, `setup_models.py` (model download from `Synaptics/yolov26n_od`), `CUSTOM_APPS.md` (custom-app guide: what the image holds at boot, how to take it over, how to package your own service) |
| `app_utils/` | Shared helpers used by the demo: camera, display, NPU setup, model paths, dependency checking |
| `torq-examples/` | **Git submodule** of [synaptics-torq/torq-examples](https://github.com/synaptics-torq/torq-examples) (pinned): the NPU runtime helpers (`utils/`), the LFM2-VL-450M engine (`LiquidAI/`), and the upstream example demos this repo's siblings follow. Model weights are not included; fetch them with each demo's setup script |

#### 3.2.3 Cloning the repo

With the board connected over `adb` (for terminal access, see [open a
terminal and log in](https://developer.synaptics.com/docs/developer-kits/coralboard/sl/get-started#4-open-a-terminal-and-log-in)),
clone the repository straight onto the board:

```sh
adb shell "git clone --recursive https://github.com/synaptics-astra-demos/sl2610-vlm-camera.git /home/root/sl2610-vlm-camera"
```

`--recursive` pulls the `torq-examples` submodule the demo code imports from.

#### 3.2.4 Panel overlay (dtbo)

The stock Astra image does not recognize our panel. Provision our panel:

**1. Back up the stock settings**:

```sh
adb shell "fw_printenv > /home/root/uboot_env_stock.txt"
adb shell "cp /etc/xdg/weston/weston.ini /home/root/weston.ini.stock"
```

**2. Install the panel files:**

```sh
adb shell "cp /home/root/sl2610-vlm-camera/scene_description/overlay/sl2619-coralboard-ws28-panel-overlay.dtbo /boot/"
adb shell "cp /home/root/sl2610-vlm-camera/scene_description/display/weston.ini /etc/xdg/weston/"
```

**3. Select the 2.8" overlay in U-Boot:**

```sh
adb shell "fw_setenv dtbo sl2619-coralboard-ws28-panel-overlay.dtbo"
adb shell "fw_setenv preboot ''"
adb shell "fw_printenv dtbo preboot"    # verify: dtbo set, preboot empty
```

**4. Power-cycle the board.** Expected: landscape desktop and `Set mode: 480x640` in dmesg. The `.dtbo` is the dtc-compiled form of `overlay/sl2619-coralboard-ws28-panel-overlay.dtso` (board-verified).

#### 3.2.5 Installing packages and models

Install the Python dependencies into a virtual environment (the pinned wheels live in the image build, not in this repo; from scratch, pip resolves them):

```sh
adb shell "python3 -m venv /home/root/sl2610-vlm-camera/.venv"
adb shell "/home/root/sl2610-vlm-camera/.venv/bin/pip install -r /home/root/sl2610-vlm-camera/requirements.txt"
```

Fetch the model set (lands under `models/Synaptics/LiquidAI-LFM2-VL-450M/`):

```sh
adb shell "cd /home/root/sl2610-vlm-camera/scene_description && python3 setup_demo.py"
```

#### 3.2.6 Creating the service (auto-start)

Enable the demo service:

```sh
adb shell "systemctl enable --now scene-description.service"
```

Or run it by hand (the 2.8" path renders straight to the panel framebuffer, no compositor, so stop the desktop first; only one process at a time may drive the panel, the camera or the NPU):

```sh
adb shell "systemctl stop weston"
adb shell "cd /home/root/sl2610-vlm-camera/scene_description && /home/root/sl2610-vlm-camera/.venv/bin/python run_gui.py --display ws-2.8-inch --prompt prompt.txt"
```

The physical capture button (Coralboard GPIO `gpiochip5:10`) is wired automatically - no flag needed.

#### 3.2.7 Reverting our changes

```sh
adb shell "fw_setenv dtbo ''"
adb shell "fw_setenv preboot show_logo"
adb shell "cp /home/root/weston.ini.stock /etc/xdg/weston/weston.ini"
```

Then power-cycle.

## 4. User guide

### 4.1 Scene description demo

- The **viewfinder** shows the live camera feed on the 2.8" display.
- Press the **capture button** to take a photo; the on-device model generates a scene description and renders it on the display. The next button press returns to the viewfinder.
- Everything runs locally - the board needs no network connection at run time.
- Headless: `run_cli.py --image <file>` describes an image without a display.

**Software flow** - what runs where:

- **Entry** - `run_gui.py::main()`: on the 2.8" panel it sets `QT_QPA_PLATFORM=offscreen` (Qt is logic only), creates the raw-framebuffer panel writer (`dsi_panel.DsiPanel`), resolves the camera, raises the NPU clocks, and starts `CameraApp`. The unit in `display/scene_description_dsi.service` launches exactly this command at boot.
- **Viewfinder** - `CameraApp._preview_loop()`: on the DSI path each frame comes from `dsi_camera.DsiCamera.read()` (white-balance-corrected, with the dead-stream/reopen policy), gets oriented, and goes to the panel via `DsiPanel.show_frame()`; the desktop path streams `app_utils.camera.Camera` frames into a Qt label instead.
- **Capture** - the physical button (`button.py`, GPIO `gpiochip5:10`) or the on-screen shutter calls `_on_capture()`, which freezes the current frame and, on the panel, dims it behind a progress bar (`dsi_ui.draw_bar`).
- **Caption** - `_describe_then_resume()`: center-crops the frozen frame to a square, resizes to 256x256, runs the vision encoder (`LFM2VL.encode_image()`), then streams the caption token by token (`LFM2VL.infer_stream(prompt)`), redrawing each chunk on the frozen photo with `dsi_ui.draw_caption()`. The engine (`torq-examples/LiquidAI/LiquidAI-LFM2-VL-450M`) wraps the W8 VMFB model set on the NPU.
- **Prompt** - `prompt.txt` holds the instruction sent with every capture ("Describe the image in one sentence:"); the service passes it via `--prompt`, and `run_gui.py` accepts either a literal string or a path.
- **Model setup** - `setup_demo.py` downloads the LFM2-VL-450M VMFB set into `models/Synaptics/LiquidAI-LFM2-VL-450M/`.

### 4.2 Object detection demo (YOLO26n)

The sibling demo in `object_detection/` runs live object detection on the camera feed:

```sh
adb shell "cd /home/root/sl2610-vlm-camera/object_detection && /home/root/sl2610-vlm-camera/.venv/bin/python setup_models.py"
adb shell "cd /home/root/sl2610-vlm-camera/object_detection && /home/root/sl2610-vlm-camera/.venv/bin/python run_gui.py --display ws-2.8-inch"
# or one-shot: run_cli.py --image <file> [--save-image]
```

Bounding boxes render over the live feed; the capture button saves the annotated frame to `/home/root/od_capture.jpg`. Inference runs on the NPU with the `cpu` buffer allocator by default (`--tda cpu`); see the directory's README for details.

### 4.3 Running your own app

Want to run your own model? Compile it with the [torq
compiler](https://developer.synaptics.com/docs/tutorials/torq/introduction), then
see [`object_detection/CUSTOM_APPS.md`](object_detection/CUSTOM_APPS.md): what
the image holds at boot (framebuffer, compositor, NPU, camera ownership), how
to take it over, and how to package your own work as a systemd service. The
YOLO26n demo in `object_detection/` is a worked example of a compiled model
running on the same camera.

### 4.4 Troubleshooting

- **No display output:** check the display cable seating, then look at `/home/root/run_gui.log` (via `adb` or a serial console) for the application state.
- **Board does not boot from the card:** connect a USB-to-serial adapter (115200 baud) and check the boot log; older images may require typing `bootmmc` at the u-boot prompt.
- **Logs and shell access:** `adb` is available over USB on the released images; the demo service is `scene-description.service` (`systemctl status scene-description`). For serial/terminal access, see [open a terminal and log in](https://developer.synaptics.com/docs/developer-kits/coralboard/sl/get-started#4-open-a-terminal-and-log-in).
