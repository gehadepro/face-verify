"""Passive presentation-attack detection (PAD) on the selfie.

Candidate model: MiniFASNet from Minivision "Silent-Face-Anti-Spoofing" (Apache-2.0), exported to ONNX
with scripts/export_minifasnet_onnx.py. Preprocessing follows that repo: face box expanded by 2.7x,
resized to 80x80, BGR, float 0-255 (no normalization), output 3 classes where class 1 = real face.

The score is ADVISORY. A single still selfie cannot prove liveness; the randomized video challenge
from the plan is a later step. If no model file is present, the check reports "not_available".
"""

from pathlib import Path

import cv2
import numpy as np

from . import CheckResult

SCALE = 2.7
SIZE = 80


def _crop(img: np.ndarray, box: np.ndarray) -> np.ndarray:
    src_h, src_w = img.shape[:2]
    x, y, bw, bh = (float(v) for v in box[:4])
    scale = min((src_h - 1) / bh, (src_w - 1) / bw, SCALE)
    nw, nh = bw * scale, bh * scale
    cx, cy = x + bw / 2, y + bh / 2
    x1, y1 = max(0.0, cx - nw / 2), max(0.0, cy - nh / 2)
    x2, y2 = min(src_w - 1.0, cx + nw / 2), min(src_h - 1.0, cy + nh / 2)
    # Shift the box back inside the image if it was clipped on one side
    if x1 == 0:
        x2 = min(src_w - 1.0, nw)
    if y1 == 0:
        y2 = min(src_h - 1.0, nh)
    if x2 == src_w - 1:
        x1 = max(0.0, x2 - nw)
    if y2 == src_h - 1:
        y1 = max(0.0, y2 - nh)
    crop = img[int(y1):int(y2) + 1, int(x1):int(x2) + 1]
    return cv2.resize(crop, (SIZE, SIZE))


class LivenessEngine:
    def __init__(self, models_dir: str, model_file: str):
        self.path = Path(models_dir) / model_file if model_file else None
        self.available = bool(self.path and self.path.is_file())
        self.model_version = model_file or None
        if self.available:
            import onnxruntime as ort

            self._session = ort.InferenceSession(str(self.path), providers=["CPUExecutionProvider"])
            self._input = self._session.get_inputs()[0].name

    def score(self, selfie_img: np.ndarray | None, face_box: np.ndarray | None) -> CheckResult:
        if not self.available:
            return CheckResult("liveness_pad", "not_available", reason="No PAD model configured (see README)")
        if selfie_img is None or face_box is None:
            return CheckResult("liveness_pad", "not_available", reason="Needs exactly one detected face in the selfie")

        crop = _crop(selfie_img, face_box).astype(np.float32)
        blob = np.transpose(crop, (2, 0, 1))[None, ...]
        out = np.asarray(self._session.run(None, {self._input: blob})[0][0], dtype=np.float64)
        if not (np.all(out >= 0) and abs(out.sum() - 1) < 1e-3):
            out = np.exp(out - out.max())
            out = out / out.sum()
        real = float(out[1]) if len(out) > 1 else float(out[0])
        return CheckResult(
            "liveness_pad", "advisory",
            reason="Uncalibrated passive PAD score (1 = looks live); reviewer decides",
            score=round(real, 4),
            details={"class_probs": [round(float(p), 4) for p in out]},
            model_version=self.model_version,
        )
