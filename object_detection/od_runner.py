# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: Copyright © 2026 Synaptics Incorporated.

"""Minimal single-output VMFB inference runner for the object detection demo.

Mirrors the single-output path of torq-examples' ``SimpleVMFBInferenceRunner``
(``utils/inference.py``) without pulling in its KV-cache machinery, which the
detection model does not use.
"""

from torq.runtime import VMFBInferenceRunner


class ODRunner:
    def __init__(self, model_path, device_uri="torq", runtime_flags=None):
        runner_kwargs = {
            "device_uri": device_uri,
            "function": "main",
            "load_model_to_mem": True,
        }
        if runtime_flags:
            runner_kwargs["runtime_flags"] = runtime_flags
        self.runner = VMFBInferenceRunner(model_path, **runner_kwargs)

    @property
    def infer_time_ms(self):
        return self.runner.infer_time_ms

    def infer(self, input_data):
        outputs = self.runner.infer([input_data])
        if isinstance(outputs, (list, tuple)):
            if len(outputs) != 1:
                raise RuntimeError(
                    f"Expected a single output tensor from the model, but got "
                    f"{len(outputs)} outputs; the detection model has one fused head."
                )
            outputs = outputs[0]
        return outputs.to_host() if hasattr(outputs, "to_host") else outputs
