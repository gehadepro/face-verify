import json
from pathlib import Path

import numpy as np
import pytest

from app.checks.face import AURA, SFACE, FaceEngine, zone
from app.config import Settings

MODELS = Path(__file__).resolve().parents[1] / "models"
CAL = Path(__file__).resolve().parents[1] / "app" / "checks" / "face_calibration.json"
HAVE_MODELS = all((MODELS / f).is_file() for f in (
    "face_detection_yunet_2023mar.onnx", "face_recognition_sface_2021dec.onnx", "scrfd_10g_bnkps.onnx", "glintr100.onnx"))


def test_zones():
    assert zone(3.2, 2.2, 3.12) == "match"
    assert zone(2.5, 2.2, 3.12) == "review"
    assert zone(1.0, 2.2, 3.12) == "no_match"


def test_calibration_matches_benchmark():
    cal = json.loads(CAL.read_text(encoding="utf-8"))
    t = cal["combined_thresholds"]
    assert t["1_in_100"] < t["1_in_1000"] < t["1_in_10000"]
    assert set(cal["models"]) == {SFACE, AURA}
    # The PDF report's per-model thresholds at 1 stranger in 1,000
    assert abs(cal["models"][SFACE]["threshold_1_in_1000"] - 0.392) < 0.002
    assert abs(cal["models"][AURA]["threshold_1_in_1000"] - 0.376) < 0.002


def test_missing_models_not_available(tmp_path):
    e = FaceEngine(str(tmp_path), "a.onnx", "b.onnx", "c.onnx", "d.onnx")
    assert not e.available
    assert e.verify(np.zeros((10, 10, 3), np.uint8), np.zeros((10, 10, 3), np.uint8))["decision"] == "not_available"


@pytest.mark.skipif(not HAVE_MODELS, reason="models not downloaded (scripts/download_models.py)")
def test_real_models_load_and_find_no_face_in_noise():
    s = Settings(_env_file=None)
    e = FaceEngine(str(MODELS), s.yunet_model, s.sface_model, s.scrfd_model, s.auraface_model)
    assert e.combined, e.status()
    noise = np.random.default_rng(0).integers(0, 256, (480, 640, 3), dtype=np.uint8)
    v = e.verify(noise, noise)
    assert v["decision"] == "retry" and "No face" in v["reason"]
