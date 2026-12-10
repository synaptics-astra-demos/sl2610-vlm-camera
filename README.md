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

## Setting up the demo

**A) Prebuilt release image (recommended):** the demo application, the Python environment (all
dependencies pre-installed into `/home/root/sl2610-vlm-camera/.venv` from pinned wheels carried by
the image build), and the models are already baked into the image, and the demo service starts
automatically at boot. There is nothing to install - connect the hardware and power on (see
[Hardware setup](#hardware-setup)).

**B) Stock Astra SL image (without the demo), or working from a checkout:** assumes an internet
connection. The application lives at `/home/root/sl2610-vlm-camera` and is started by
`scene-description.service`:

1. Copy (or `git clone --recursive`) this repository to the board at `/home/root/sl2610-vlm-camera`.
   (Plain clones need `git submodule update --init --recursive` afterwards - the demo code
   imports from the `torq-examples` submodule.)
2. Install the Python dependencies into a virtual environment:
   ```sh
   python3 -m venv /home/root/sl2610-vlm-camera/.venv
   /home/root/sl2610-vlm-camera/.venv/bin/pip install -r /home/root/sl2610-vlm-camera/requirements.txt
   ```
3. Fetch the LFM2-VL-450M model set with `scene_description/setup_demo.py` (lands under
   `models/Synaptics/LiquidAI-LFM2-VL-450M/`).
4. Enable and start the demo service:
   ```sh
   systemctl enable --now scene-description.service
   ```

The pinned wheels themselves live in the image build, not in this repo: the repo declares
dependencies, the image ships them (path A) or pip resolves them (path B).

## Getting the 2.8" display and demo working on a stock image

The stock Astra image drives the Waveshare 7" panel. To run this demo (or any
app) on the 2.8" DSI panel from a stock image, provision the panel from Linux
on the board - no serial console or USB-UART adapter needed. **On v2.7.0+
stock images the kernel enables `fw_setenv` support, so the entire switch is
copy the `.dtbo`, set the env, power-cycle - no image hosting and no rebuild
required.** On older images (v2.6.x) the stock `fw_setenv` cannot write the
env (the image's two-device `/etc/fw_env.config` puts it in a format U-Boot
never writes); there, use `scene_description/tools/uboot_env.py` instead (step
3).

**1. Back up the stock settings** (needed by the switch-back below):

```sh
cd /home/root/sl2610-vlm-camera/scene_description
python3 tools/uboot_env.py --backup /home/root/panel_env_backup.bin
cp /etc/xdg/weston/weston.ini /home/root/weston.ini.stock
```

**2. Install the panel files:**

```sh
cp overlay/sl2619-coralboard-ws28-panel-overlay.dtbo /boot/
cp display/weston.ini /etc/xdg/weston/
```

**Do not touch the `syna_drm` driver** - no modules-load edits, no late-load
service. The framebuffer is created by the driver's early probe inside the
fastlogo handoff window; delaying or blacklisting it blanks the panel until a
power-cycle. (An earlier revision of these instructions recommended a
late-load service - a failed experiment, removed here.)

Only the currently booted A/B slot is modified; the other slot stays stock on
purpose, so a failed boot fails over to a clean slot.

**3. Select the 2.8" overlay in U-Boot.**

*v2.7.0+ (kernel `fw_setenv` support):*

```sh
fw_setenv dtbo sl2619-coralboard-ws28-panel-overlay.dtbo
fw_setenv preboot ''
fw_printenv dtbo preboot    # verify: dtbo set, preboot empty
```

*Older images (v2.6.x):* `tools/uboot_env.py` writes all redundant env copies
and verifies each write (on a fresh board no environment has been written yet,
so it starts from the build's stock defaults):

```sh
python3 tools/uboot_env.py --set dtbo=sl2619-coralboard-ws28-panel-overlay.dtbo
python3 tools/uboot_env.py --set preboot=
python3 tools/uboot_env.py   # verify: dtbo set, preboot empty
```

**4. Power-cycle the board.** Expected: landscape desktop and `Set mode:
480x640` in dmesg. The `.dtbo` is the dtc-compiled form of
`overlay/sl2619-coralboard-ws28-panel-overlay.dtso` (board-verified).

**5. Run the demo** (app + venv per [Setting up the demo](#setting-up-the-demo)):

```sh
systemctl stop weston
python3 run_gui.py --display ws-2.8-inch --prompt prompt.txt
```

The 2.8" path renders straight to the panel framebuffer (no compositor), so
only one process at a time may drive the panel, the camera or the NPU. The
physical capture button (Coralboard GPIO `gpiochip5:10`) is wired
automatically - no flag needed.

### Switching back to the 7" panel (stock)

```sh
fw_setenv dtbo sl2619-coralboard-ws-7inch.dtbo 2>/dev/null ||   fw_setenv dtbo ''
fw_setenv preboot show_logo
cp /home/root/weston.ini.stock /etc/xdg/weston/weston.ini
```

(Older images: `python3 tools/uboot_env.py --set dtbo= --set preboot=show_logo`.)

then power-cycle. The 7" panel is the image default, so this returns the board
to stock behavior.

## Repository contents

| Path | Description |
| --- | --- |
| `README.md` | This file |
| `requirements.txt` | Python dependencies for the demo (pre-installed in the image venv, or pip-installed from scratch - see Setting up the demo) |
| `scene_description/` | The demo application: `run_gui.py` (viewfinder, capture button flow, caption rendering on the 2.8" DSI panel), `run_cli.py` (headless runner), camera/display/button drivers, `setup_demo.py` (model download), `display/` (systemd units + weston config), `overlay/` (panel device-tree overlay for stock images), `tools/uboot_env.py` (u-boot env provisioning) |
| `object_detection/` | Sibling demo: live YOLO26n object detection on the camera feed (bounding boxes on the 2.8" DSI panel or a Qt window), `run_cli.py` one-shot runner, `setup_models.py` (model download from `Synaptics/yolov26n_od`), `CUSTOM_APPS.md` (custom-app guide: what the image holds at boot, how to take it over, how to package your own service) |
| `app_utils/` | Shared helpers used by the demo: camera, display, NPU setup, model paths, dependency checking |
| `torq-examples/` | **Git submodule** of [synaptics-torq/torq-examples](https://github.com/synaptics-torq/torq-examples) (pinned): the NPU runtime helpers (`utils/`), the LFM2-VL-450M engine (`LiquidAI/`), and the upstream example demos this repo's siblings follow. Model weights are not included; fetch them with each demo's setup script |

## Troubleshooting

- **No display output:** check the display cable seating, then look at `/home/root/run_gui.log` (via `adb` or a serial console) for the application state.
- **Board does not boot from the card:** connect a USB-to-serial adapter (115200 baud) and check the boot log; older images may require typing `bootmmc` at the u-boot prompt.
- **Logs and shell access:** `adb` is available over USB on the released images; the demo service is `scene-description.service` (`systemctl status scene-description`).

## Documentation

- Blog post: Build Your Own AI-Powered Camera with Coralboard SL (LINK-TO-COME)
