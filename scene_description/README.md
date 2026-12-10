# Image Capture and Scene Description App

Visual scene description demonstrating image understanding on the **Synaptics Astra SL26xx series**.
Press the shutter button to capture a photo from the camera; **LiquidAI LFM2-VL-450M** then
describes it on the Torq NPU, with the W8 model set (vision encoder and decoder) both running on-chip.

Two displays are supported, both running the same app:

| Display | Panel setup |
|---|---|
| <img src="images/panel-7inch.jpg" width="240"><br>[Waveshare 7" panel](https://www.waveshare.com/7inch-hdmi-lcd-h.htm) | none (or `./setup/portrait_setup.sh`) |
| <img src="images/panel-2.8inch.jpg" width="180"><br>[Waveshare 2.8" panel](https://www.waveshare.com/2.8inch-dpi-lcd.htm) | one-time setup below |

A headless `run_cli.py` (no display) also works with either camera.

## Hardware Setup

This example is compatible with the following hardware:
- Astra Machina SL2610 Dev Kit
- Synaptics Coralboard

Machina Dev Kit
- For setup instructions, see the [Setting up the hardware guide](https://synaptics-astra.github.io/doc/v/latest/quickstart/hw_setup.html)

Coralboard
- For setup instructions, see the [Synaptics Coralboard Site](https://developer.synaptics.com/docs/developer-kits/coralboard/sl/get-started)

Display (pick one, see the photos above):
- **Waveshare 7" panel** ([7inch HDMI LCD (H)](https://www.waveshare.com/7inch-hdmi-lcd-h.htm), stock on many images)
- **Waveshare 2.8" panel** ([2.8inch DPI LCD](https://www.waveshare.com/2.8inch-dpi-lcd.htm) - 480x640 portrait glass, 640x480 landscape output, GT911 touch) - see [Running on the Waveshare 2.8" panel](#running-on-the-waveshare-28-panel)

## Prerequisites
Ensure your board has the following installed:

**Astra SDK "OOBE" Image** (Default):
- [SL2619 OOBE Image](https://github.com/synaptics-astra/sdk/releases)
- The image includes important software components such as `git` and `python3`

## 🔧 Installation

### Setup the base environment

Clone the repository including submodules, run setup scripts, and install base Python dependencies according to the [Top Level Readme Installation Section](../README.md#installation)

### Install example-specific dependencies

(with the virtual environment still active from the top-level step)

```bash
cd scene_description

pip install -r requirements.txt
```

### Download Models

Download the LiquidAI LFM2-VL-450M model files from HuggingFace by running this setup script.

```bash
python setup_demo.py
```

Model files are stored to `../models/Synaptics/LiquidAI-LFM2-VL-450M/` (at the repository root).

## 🖼️ Running on the Waveshare 7" panel

Set up the display environment (required for visual output):

```bash
export XDG_RUNTIME_DIR=/var/run/user/0
export WAYLAND_DISPLAY=wayland-1
```

For portrait mode on an 800x480 display, run the shared portrait setup script **from the repository root** (see the [Top Level Readme Device Configuration section](../README.md#device-configuration)):

```bash
cd ..
./setup/portrait_setup.sh
cd scene_description
```

This configures Weston for portrait orientation and exports the following for apps:

```bash
export ORIENTATION=portrait
export DISPLAY_WIDTH=480
export DISPLAY_HEIGHT=800
```

If you are not using the shared script, set `ORIENTATION` directly in `run_gui.py`:

```python
ORIENTATION = "portrait"
```

Run the app (`ws-7-inch` is the default display):

```bash
python3 run_gui.py
```

Press the shutter button in the UI to capture an image from the connected
camera; the captured photo and prompt are sent to LFM2-VL-450M on the NPU,
and the description is shown once generated. The physical capture button
(Coralboard GPIO `gpiochip5:10`, when present) works here too - capture is
triggered by either the touch shutter or the button.

## Running on the Waveshare 2.8" panel

### One-time panel setup

The stock image drives a different panel. The steps below, run **on the
board** from this directory, point the display pipeline at the 2.8" panel.
No serial console / USB-UART converter is needed. **On v2.7.0+ stock images
the kernel enables `fw_setenv` support: copy the `.dtbo`, set the env,
power-cycle - no image hosting and no rebuild required.** On older images
(v2.6.x) the stock `fw_setenv` cannot write the env (the image's two-device
`/etc/fw_env.config` puts it in a format U-Boot never writes); use
`tools/uboot_env.py` instead (step 3).

**1. Back up the stock settings** (used by the switch-back below):

```bash
python3 tools/uboot_env.py --backup /home/root/panel_env_backup.bin
cp /etc/xdg/weston/weston.ini /home/root/weston.ini.stock
```

**2. Install the panel files:**

```bash
cp overlay/sl2619-coralboard-ws28-panel-overlay.dtbo /boot/
cp display/weston.ini /etc/xdg/weston/
```

**Do not touch the `syna_drm` driver** - no modules-load edits, no late-load
service. The framebuffer is created by the driver's early probe inside the
fastlogo handoff window; delaying or blacklisting it blanks the panel until a
power-cycle. (An earlier revision of these instructions recommended a
late-load service - a failed experiment, removed here.)

The same procedure, from a clean checkout, is in the root README under
"Getting the 2.8\" display and demo working on a stock image".

Only the currently booted slot is modified - the other A/B slot is left
stock on purpose. If a boot ever fails, the board fails over to that
clean slot and boots normally; re-run these steps from there (or use the
switch-back below to return to stock).

**3. Select the 2.8" overlay in U-Boot.**

*v2.7.0+ (kernel `fw_setenv` support):*

```bash
fw_setenv dtbo sl2619-coralboard-ws28-panel-overlay.dtbo
fw_setenv preboot ''
fw_printenv dtbo preboot    # verify: dtbo set, preboot empty
```

*Older images (v2.6.x):* `tools/uboot_env.py` writes all redundant env copies
and verifies each write (on a fresh board no environment has been written yet,
so it starts from the build's stock defaults):

```bash
python3 tools/uboot_env.py --set dtbo=sl2619-coralboard-ws28-panel-overlay.dtbo
python3 tools/uboot_env.py --set preboot=
python3 tools/uboot_env.py   # verify: dtbo set, preboot empty
```

**4. Power-cycle the board.** Expected: landscape desktop, `Set mode:
480x640` in dmesg.

The `.dtbo` is the dtc-compiled form of
`overlay/sl2619-coralboard-ws28-panel-overlay.dtso` (board-verified).


### Run the app

The app is the same `run_gui.py` with `--display ws-2.8-inch`: full-screen
viewfinder, PHOTO TAKEN confirmation, caption over the frozen photo, model
preloaded at start - and the next button press returns to the viewfinder.

The 2.8" display renders straight to the panel framebuffer (no compositor),
so stop the desktop first. Only one process may drive the panel, the camera
or the NPU at a time - close any other instance of this app (or another
display app) before running:

```bash
systemctl stop weston
python3 run_gui.py --display ws-2.8-inch --prompt prompt.txt
```

The physical capture button (Coralboard GPIO `gpiochip5:10`) is wired in
automatically - no flag needed. The panel shows a **STARTING** status frame
at launch (and **CAMERA
STARTING** while the sensor comes up), and the first **PHOTO TAKEN** frame
dims the side strips that are cropped out before the VLM. The model preloads
at start, so the first capture is instant.

The screen is the raw panel framebuffer (`dsi_panel.py` - no compositor)
and the camera pipeline is the tuned one for this mount (`dsi_camera.py`):
EMA frame smoothing, soft auto-exposure on the sensor subdev, display white
balance, dead-stream reopen, and the verified upright orientation. The model
sees the white-balance-corrected frame (horizontally flipped).

### Switching back to the Waveshare 7" panel

```bash
fw_setenv dtbo ''
fw_setenv preboot show_logo
cp /home/root/weston.ini.stock /etc/xdg/weston/weston.ini
```

(Older images: `python3 tools/uboot_env.py --set dtbo= --set preboot=show_logo`.)

then power-cycle. The 7" panel is the image default, so this returns the
board to stock behavior.


## Run without a display

`run_cli.py` takes one photo from the camera (`--camera-device auto`, the default) and prints the description in the terminal, using the same model and prompt as the GUI. The photo is saved to `scene_capture.jpg`.

```bash
python3 run_cli.py
```

To describe a picture file instead of using the camera, for example one of the samples:

```bash
python3 run_cli.py --image ../samples/dog_bike_car.jpg
```

It takes `--camera-device`, `--prompt`, `--models` and `--no-refresh` like the GUI.

## Cameras

Both USB (UVC) cameras and MIPI CSI cameras are supported. A USB camera is used as is, since it auto-exposes on its own. A MIPI CSI camera (for example the OV5647 on the Coralboard sensor hat) has no working auto-exposure and produces black frames at its default gain, so the app sets its exposure and white balance and tunes the gain from the image brightness when the camera opens (about one second). To use the CSI camera when a USB camera is also connected, pass `--camera-device /dev/video0`.

The camera image is not rotated by default. If it appears upside down, add `--rotate 180` (to `run_gui.py` or `run_cli.py`).

## Options

- `--display`: (GUI) target panel - `ws-7-inch` (default, Waveshare 7" panel via Wayland/Qt) or `ws-2.8-inch` (Waveshare 2.8" panel, viewfinder straight on the panel's raw framebuffer with Qt offscreen, PHOTO TAKEN/caption UI, model preloaded at start)
- `--camera-device`: camera to use, e.g. `/dev/video0`, or `auto` (default) to pick the first camera found (a USB camera is preferred over a MIPI CSI camera when both are connected)
- `--rotate`: rotate the camera feed clockwise by `0` (default), `90`, `180` or `270` degrees. If your camera is mounted upside down, use `--rotate 180`
- `--prompt`: prompt sent to the VLM for each captured photo - a literal string or a path to a text file (this directory's `prompt.txt` is the one-sentence form). Defaults to `"Describe this image in two sentences."`
- `--models`: directory holding the LFM2-VL-450M assets, defaults to `../models/Synaptics/LiquidAI-LFM2-VL-450M/`
- `--no-refresh`: skip the Hugging Face freshness check (offline/airgapped runs)
- `--window-size`: (GUI) window size as `WxH`; default is the orientation-specific size (640x480 with `--display ws-2.8-inch`)

Example, asking a more specific question instead of the default caption prompt:

```bash
python3 run_gui.py --prompt "What is the main object in this photo, and what color is it?"
```

This example is built on **LFM2-VL-450M**, a redistribution of a model created by
**Liquid AI, Inc.**, licensed under the **LFM Open License v1.0**.
