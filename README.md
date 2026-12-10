# AI-Powered Camera Built with Synaptics Coralboard SL

A reference design for an AI-powered camera built on the **Synaptics Coralboard SL**, with a **2.8" display**. It accompanies the blog post [Build Your Own AI-Powered Camera with Coralboard SL](LINK-TO-COME).

> **Status:** work in progress. A prebuilt Yocto image is published in [Releases](../../releases). The Python application that runs on it will be added to this repo later.

## Overview

This project shows how to turn a Coralboard SL and the camera reference kit into a standalone AI camera. The board captures images, runs AI models on-device, and shows the results on the 2.8" display. No cloud connection is needed for inference.

## What you need

- Synaptics Coralboard SL
- The camera reference kit, including the 2.8" display and camera module
- Micro SD card
- A computer to flash the image

## Getting started

### 1. Flash the prebuilt image

1. Download the latest image from [Releases](../../releases).
2. Use Balena Etcher to flash the micro SD card.
3. Plug the SD card into the Coralboard SL
4. Connect the camera and display, then power on the board.

### 2. Run the application

[Coming soon: the Python application and instructions for running it will be added to this repo.]

## Repository contents

| Path | Description |
| --- | --- |
| `README.md` | This file |


## Documentation

- Blog post: Build Your Own AI-Powered Camera with Coralboard SL (LINK-TO-COME)

## Support

Please open an [issue](../../issues) for bugs or questions.

## License

Info coming soon. 