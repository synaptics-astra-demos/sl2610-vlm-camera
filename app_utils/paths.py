# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: Copyright (c) 2026 Synaptics Incorporated.

"""Filesystem locations for the VLM camera demo repo.

``MODELS_DIR`` is the demo models directory (repo-root/models by default). It is passed explicitly as
``base_dir`` to the (parameterized) torq-examples download helpers so models land
here rather than inside the ``torq_examples`` submodule.
"""

from __future__ import annotations

import os
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent
MODELS_DIR = Path(os.getenv("MODELS", str(_REPO_ROOT / "models")))

__all__ = ["MODELS_DIR"]
