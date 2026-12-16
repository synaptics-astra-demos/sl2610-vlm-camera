# Custom applications on the Astra image — behind the scenes

This demo is not a product; it is an example of *one* application running on the
shipped image. If you are building your own application on this platform, this
guide walks through what the shipped image actually does at boot, how to take it
over, and how to package your own work as a service — the same way this demo
does it, minus the abstraction.

Everything below was run by hand on a SL2610 coralboard with the shipped image.

## 1. What is running, and what it owns

The shipped image auto-starts exactly one demo:

```sh
systemctl status scene-description        # the VLM camera demo
systemctl list-units --state=running      # everything else that is up
```

`scene-description.service` matters to you because of what it holds:

| Resource | Held by | Why you care |
|---|---|---|
| `/dev/fb0` (the panel) | whichever process writes it — the demo, or weston | only one writer at a time; two writers = corrupt/blank panel |
| weston (Wayland compositor) | stopped by the demo's `ExecStartPre` | your Qt/Wayland app needs it; a raw-fb app does not |
| the NPU | the demo's inference loop | the runtime is **single-flow**: one inference context at a time |
| the CSI camera (`ov5647`) | the demo's `CaptureCamera` | one opener at a time; second opener fails or gets stale frames |

Check who holds what yourself:

```sh
ps | grep python                  # demo processes
ls -l /dev/fb0                    # the panel node
systemctl is-active weston        # compositor state
```

## 2. Freeing the platform

Stop the shipped demo so your code (or this demo) can own the platform:

```sh
systemctl stop scene-description     # releases NPU + camera + panel
systemctl disable scene-description  # optional: keep it down across reboots
systemctl start weston               # optional: bring the desktop back
```

Notes learned the hard way:

- `stop` is enough for a one-off experiment; `disable` persists until you
  `systemctl enable` it again. A reboot with the service still *enabled*
  restores the shipped state — that is deliberate, the image boots into the demo.
- Stopping `scene-description` leaves weston stopped (its `ExecStartPre` stopped
  it). Start weston yourself if your app is a Wayland client; leave it stopped
  if your app writes `/dev/fb0` directly (like `run_gui.py --display ws-2.8-inch`).
- Do **not** blacklist or delay `syna_drm`: the framebuffer is created during the
  early boot handoff, and disturbing that probe blanks the panel until reboot.

## 3. Running this demo by hand

On the shipped image the tree lives at `/home/root/sl2610-vlm-camera`
(older images: `/home/root/sl2610-examples`). The venv is self-contained:

```sh
VENV=/home/root/sl2610-vlm-camera/.venv/bin/python
cd /home/root/sl2610-vlm-camera/object_detection

# first run only, needs network: fetches yolo26n_npu.vmfb + metadata + labels
# (~3 MB) into models/Synaptics/yolov26n_od/. Offline boards: copy those three
# files from https://huggingface.co/Synaptics/yolov26n_od manually instead.
$VENV setup_models.py

# one-shot detection, no panel involved:
$VENV run_cli.py --image path/to.jpg          # or --camera-device auto

# live viewfinder on the 2.8" panel:
$VENV run_gui.py --display ws-2.8-inch
```

Two environment facts that will bite you otherwise:

- **Allocator:** run with `--tda cpu` (the default here). The `dmabuf` allocator
  faults in XRAM (`xram_write: accessing memory out of bounds`) with
  torq_runtime 2.3.0 + the current `yolo26n_npu.vmfb`. Inference still runs on
  the NPU either way — the flag only picks where buffers live.
- **Qt on the panel runs headless.** On the raw-framebuffer panel, Qt is
  logic only (`QT_QPA_PLATFORM=minimal` plus
  `QT_QPA_PLATFORM_PLUGIN_PATH=/usr/lib/plugins/platforms`, since the image's
  Qt plugin set has no offscreen plugin); pixels go to `/dev/fb0` via
  `framebuffer.py`. On a Wayland panel (7"), Qt is a normal client instead.

## 4. Packaging your own application as a service

The shipped unit is at `/etc/systemd/system/scene-description.service`. Read it:

```sh
cat /etc/systemd/system/scene-description.service
```

Everything your unit needs is in that file; the pieces and why:

```ini
[Unit]
Description=...
After=multi-user.target

[Service]
Type=simple
# Qt as a logic-only process on the raw-fb panel:
Environment=QT_QPA_PLATFORM=minimal
Environment=QT_QPA_PLATFORM_PLUGIN_PATH=/usr/lib/plugins/platforms
# venv libs first (Qt symbol stubs live there):
Environment=LD_LIBRARY_PATH=/home/root/sl2610-vlm-camera/.venv/lib
# Take the panel over deterministically: stop conflicting services and wait
# for the DRM connector before starting your process:
ExecStartPre=/bin/sh -c 'systemctl stop weston.socket weston 2>/dev/null; \
  for i in $(seq 1 60); do \
    [ -d /sys/class/drm/card0-DPI-1 ] && exit 0; sleep 1; \
  done; exit 1'
WorkingDirectory=/home/root/sl2610-vlm-camera/scene_description
ExecStart=/home/root/sl2610-vlm-camera/.venv/bin/python run_gui.py ...
Restart=on-failure
RestartSec=5
StandardOutput=append:/home/root/run_gui.log
StandardError=append:/home/root/run_gui.log
```

Install yours:

```sh
# write your unit, then:
systemctl daemon-reload
systemctl enable --now your-app.service
journalctl -u your-app.service -f        # or tail your StandardOutput log
```

Rules this platform enforces (each one cost a debugging session):

1. **One fb0 writer.** Stop weston (and any other demo) before your process
   writes the panel — `ExecStartPre` is the place to do it, not your code.
2. **One NPU inference flow.** Serialize with a lock; two concurrent
   `VMFBInferenceRunner` flows corrupt each other's device buffers.
3. **NPU clocks.** Raise for inference, restore after: see `app_utils/npu.py`
   (`setup_npu_for_inference` / `cleanup_npu_after_inference`).
4. **Camera on the path:** use `capture.CaptureCamera` — it owns the dead
   stream policy (tear down after 2.5 s stale, reopen every 15 s, i2c sensor
   reset after ~2 min) and the white-balance/gain handling. A bare
   `cv2.VideoCapture` on `/dev/video0` will not negotiate the ISP pipeline.
5. **Enablement is preset-driven.** The image's vendor preset disables
   everything by default; the shipped demo adds its own preset file plus a
   `multi-user.target.wants` symlink. Mirror both if you want yours enabled.

## 5. Code worth reusing

| Piece | What it gives you |
|---|---|
| `app_utils/camera.py` | camera discovery, gstreamer pipeline for CSI/ISP nodes, controls, streaming |
| `app_utils/npu.py` | NPU clock management (max/min) |
| `object_detection/capture.py` | -path camera with dead-stream policy + WB/gain |
| `object_detection/framebuffer.py`, `panel_ui.py` | raw-framebuffer panel driver (rotation, status frames) |
| `torq-examples/utils/inference.py` | `SimpleVMFBInferenceRunner` - the upstream single-output VMFB runner |
| `torq-examples/utils/` (submodule) | upstream helpers: preprocess, vision math, YOLO postprocess/annotation, camera/display pipeline |

The pattern in one sentence: **systemd owns the handoff, your process owns the
hardware while it runs, and everything stateful (clocks, streams, panel writer)
has exactly one owner at a time.**
