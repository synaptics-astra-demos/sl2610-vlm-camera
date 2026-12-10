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
     - 3.2.5 [Installing the demo](#325-installing-the-demo)
     - 3.2.6 [Starting the demo](#326-starting-the-demo)
     - 3.2.7 [Switching back to the 7" panel](#327-switching-back-to-the-7-panel-stock)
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

### Useful links

- Getting started: <https://developer.synaptics.com/docs/developer-kits/coralboard/sl/get-started>
- Attaching the MIPI DSI display: [https://developer.synaptics.com/docs/developer-kits/coralboard/sl/get-started/user-guide#attach-mipi-dsi-display-optional](https://developer.synaptics.com/docs/developer-kits/coralboard/sl/user-guide#attach-mipi-dsi-display-optional)
- Open a terminal and log in: [https://developer.synaptics.com/docs/developer-kits/coralboard/sl/get-started#4-open-a-terminal-and-log-in](https://developer.synaptics.com/docs/developer-kits/coralboard/sl/get-started#4-open-a-terminal-and-log-in)
- Connect to a network (recommended): [https://developer.synaptics.com/docs/developer-kits/coralboard/sl/get-started#5-connect-to-a-network-recommended](https://developer.synaptics.com/docs/developer-kits/coralboard/sl/get-started#5-connect-to-a-network-recommended)
- Prepare the image for the SD card: [https://developer.synaptics.com/docs/developer-kits/coralboard/sl/get-started#2-prepare-the-image-for-the-sd-card](https://developer.synaptics.com/docs/developer-kits/coralboard/sl/get-started#2-prepare-the-image-for-the-sd-card)
- Camera connection: covered by the kit documentation (no dedicated web link yet)
- Datasheet (pinouts, GPIO): [https://developer.synaptics.com/docs/developer-kits/coralboard/sl/get-started/datasheet](https://developer.synaptics.com/docs/developer-kits/coralboard/sl/datasheet)

## 2. Connecting the peripherals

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

This path starts from a **stock Astra SL image** (no demo baked in) and provisions everything on the board: the 2.8" panel, the demo application, and its Python environment. It assumes an internet connection - see [connect to a network (recommended)](https://developer.synaptics.com/docs/developer-kits/coralboard/sl/get-started#5-connect-to-a-network-recommended)
(or the [Coral SL2610 getting-started guide, step 5](https://developers.google.com/coral/products/SL2610-get-started#5_connect_to_a_network_recommended)).

The panel switch alone needs no image hosting and no rebuild: the v2.7.0+ kernel enables `fw_setenv` support, so pointing the stock image at the 2.8" panel is copy the `.dtbo`, set the env, power-cycle ([3.2.4](#324-panel-overlay-dtbo)).

#### 3.2.2 File structure

| Path | Description |
| --- | --- |
| `README.md` | This file |
| `requirements.txt` | Python dependencies for the demo (pre-installed in the image venv, or pip-installed from scratch - see [3.2.5](#325-installing-the-demo)) |
| `scene_description/` | The demo application: `run_gui.py` (viewfinder, capture button flow, caption rendering on the 2.8" DSI panel), `run_cli.py` (headless runner), camera/display/button drivers, `setup_demo.py` (model download), `display/` (systemd units + weston config), `overlay/` (panel device-tree overlay for stock images) |
| `object_detection/` | Sibling demo: live YOLO26n object detection on the camera feed (bounding boxes on the 2.8" DSI panel or a Qt window), `run_cli.py` one-shot runner, `setup_models.py` (model download from `Synaptics/yolov26n_od`), `CUSTOM_APPS.md` (custom-app guide: what the image holds at boot, how to take it over, how to package your own service) |
| `app_utils/` | Shared helpers used by the demo: camera, display, NPU setup, model paths, dependency checking |
| `torq-examples/` | **Git submodule** of [synaptics-torq/torq-examples](https://github.com/synaptics-torq/torq-examples) (pinned): the NPU runtime helpers (`utils/`), the LFM2-VL-450M engine (`LiquidAI/`), and the upstream example demos this repo's siblings follow. Model weights are not included; fetch them with each demo's setup script |

#### 3.2.3 Cloning the repo

Get this repository onto the board (via `git`, `adb push`, or a USB stick) at:

```
/home/root/sl2610-vlm-camera
```

To get files onto (or shell access to) the board, see [open a terminal and
log in](https://developer.synaptics.com/docs/developer-kits/coralboard/sl/get-started#4-open-a-terminal-and-log-in).
The demo code imports from the `torq-examples` submodule, so a plain clone needs:

```sh
git submodule update --init --recursive
```

(or clone with `git clone --recursive` in the first place).

#### 3.2.4 Panel overlay (dtbo)

The stock Astra image drives the Waveshare 7" panel. Provision the 2.8" DSI panel from Linux on the board - no serial console or USB-UART adapter needed:

**1. Back up the stock settings** (needed by the switch-back in [3.2.7](#327-switching-back-to-the-7-panel-stock)):

```sh
cd /home/root/sl2610-vlm-camera/scene_description
fw_printenv > /home/root/uboot_env_stock.txt
cp /etc/xdg/weston/weston.ini /home/root/weston.ini.stock
```

**2. Install the panel files:**

```sh
cp overlay/sl2619-coralboard-ws28-panel-overlay.dtbo /boot/
cp display/weston.ini /etc/xdg/weston/
```

**Do not touch the `syna_drm` driver** - no modules-load edits, no late-load service. The framebuffer is created by the driver's early probe inside the fastlogo handoff window; delaying or blacklisting it blanks the panel until a power-cycle. (An earlier revision of these instructions recommended a late-load service - a failed experiment, removed here.)

Only the currently booted A/B slot is modified; the other slot stays stock on purpose, so a failed boot fails over to a clean slot.

**3. Select the 2.8" overlay in U-Boot:**

```sh
fw_setenv dtbo sl2619-coralboard-ws28-panel-overlay.dtbo
fw_setenv preboot ''
fw_printenv dtbo preboot    # verify: dtbo set, preboot empty
```

**4. Power-cycle the board.** Expected: landscape desktop and `Set mode: 480x640` in dmesg. The `.dtbo` is the dtc-compiled form of `overlay/sl2619-coralboard-ws28-panel-overlay.dtso` (board-verified).

#### 3.2.5 Installing the demo

Install the Python dependencies into a virtual environment (the pinned wheels live in the image build, not in this repo; from scratch, pip resolves them):

```sh
python3 -m venv /home/root/sl2610-vlm-camera/.venv
/home/root/sl2610-vlm-camera/.venv/bin/pip install -r /home/root/sl2610-vlm-camera/requirements.txt
```

Fetch the model set (lands under `models/Synaptics/LiquidAI-LFM2-VL-450M/`):

```sh
cd /home/root/sl2610-vlm-camera/scene_description
python3 setup_demo.py
```

#### 3.2.6 Starting the demo

Enable the demo service:

```sh
systemctl enable --now scene-description.service
```

Or run it by hand (the 2.8" path renders straight to the panel framebuffer, no compositor, so stop the desktop first; only one process at a time may drive the panel, the camera or the NPU):

```sh
systemctl stop weston
cd /home/root/sl2610-vlm-camera/scene_description
/home/root/sl2610-vlm-camera/.venv/bin/python run_gui.py --display ws-2.8-inch --prompt prompt.txt
```

The physical capture button (Coralboard GPIO `gpiochip5:10`) is wired automatically - no flag needed.

#### 3.2.7 Switching back to the 7" panel (stock)

```sh
fw_setenv dtbo ''
fw_setenv preboot show_logo
cp /home/root/weston.ini.stock /etc/xdg/weston/weston.ini
```

then power-cycle. The 7" panel is the image default, so this returns the board to stock behavior.

## 4. User guide

### 4.1 Scene description demo

- The **viewfinder** shows the live camera feed on the 2.8" display.
- Press the **capture button** to take a photo; the on-device model generates a scene description and renders it on the display. The next button press returns to the viewfinder.
- Everything runs locally - the board needs no network connection at run time.
- Headless: `run_cli.py --image <file>` describes an image without a display.

### 4.2 Object detection demo (YOLO26n)

The sibling demo in `object_detection/` runs live object detection on the camera feed:

```sh
cd /home/root/sl2610-vlm-camera/object_detection
/home/root/sl2610-vlm-camera/.venv/bin/python setup_models.py   # one-time, ~3 MB
/home/root/sl2610-vlm-camera/.venv/bin/python run_gui.py --display ws-2.8-inch
# or one-shot: run_cli.py --image <file> [--save-image]
```

Bounding boxes render over the live feed; the capture button saves the annotated frame to `/home/root/od_capture.jpg`. Inference runs on the NPU with the `cpu` buffer allocator by default (`--tda cpu`); see the directory's README for details.

### 4.3 Running your own app

Building something on this platform instead of running a shipped demo? See [`object_detection/CUSTOM_APPS.md`](object_detection/CUSTOM_APPS.md): what the image holds at boot (framebuffer, compositor, NPU, camera ownership), how to take it over, and how to package your own work as a systemd service.

### 4.4 Troubleshooting

- **No display output:** check the display cable seating, then look at `/home/root/run_gui.log` (via `adb` or a serial console) for the application state.
- **Board does not boot from the card:** connect a USB-to-serial adapter (115200 baud) and check the boot log; older images may require typing `bootmmc` at the u-boot prompt.
- **Logs and shell access:** `adb` is available over USB on the released images; the demo service is `scene-description.service` (`systemctl status scene-description`).
