# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: Copyright © 2026 Synaptics Incorporated.

"""Board-level NPU setup, re-exported from the torq-examples submodule so every app shares one import path.

The Torq runtime is what actually runs on the NPU, so its own clock/frequency setup is the
source of truth here rather than a local reimplementation — this module is just the stable
``app_utils`` entry point apps use instead of reaching into the ``torq-examples`` submodule directly.
"""

from utils.npu import configure_npu_userspace_frequency
from utils.runtime import (build_runtime_flags, cleanup_npu_after_inference,
                           setup_npu_for_inference)

__all__ = [
    "build_runtime_flags", "cleanup_npu_after_inference", "configure_npu_userspace_frequency",
    "setup_npu_for_inference",
]
