"""Export Minivision's MiniFASNetV2 anti-spoofing model to ONNX for the liveness check.

Run this INSIDE a clone of https://github.com/minivision-ai/Silent-Face-Anti-Spoofing (Apache-2.0),
with torch installed:

    git clone https://github.com/minivision-ai/Silent-Face-Anti-Spoofing
    cd Silent-Face-Anti-Spoofing
    pip install torch onnx
    python /path/to/export_minifasnet_onnx.py resources/anti_spoof_models/2.7_80x80_MiniFASNetV2.pth minifasnet_v2_80x80.onnx

Then copy the .onnx file into the POC models folder (poc/api/models/).
If the repo layout has changed, adapt the two imports below.
"""

import sys
from collections import OrderedDict

import torch

from src.model_lib.MiniFASNet import MiniFASNetV2  # type: ignore
from src.utility import get_kernel  # type: ignore


def main(weights: str, out: str) -> None:
    model = MiniFASNetV2(conv6_kernel=get_kernel(80, 80))
    state = torch.load(weights, map_location="cpu")
    state = OrderedDict((k.replace("module.", "", 1), v) for k, v in state.items())
    model.load_state_dict(state)
    model.eval()
    dummy = torch.zeros(1, 3, 80, 80)
    torch.onnx.export(model, dummy, out, input_names=["input"], output_names=["logits"], opset_version=12)
    print(f"wrote {out}")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    main(sys.argv[1], sys.argv[2])
