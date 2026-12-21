"""Measure what one face verification costs: time, CPU, cores used and memory.

Usage (from poc/api, with the models downloaded):
    python scripts/bench_cpu.py id_photo.jpg selfie.jpg
Use photos of someone who agreed. Nothing is saved.
Linux/macOS only (uses the `resource` module for peak memory).

It runs the check with all CPU cores, then with 1 core, so you can size a server:
  - "cores busy" = CPU time / wall time: how many cores one check keeps busy
  - "1 core" time = what a single check costs when many run side by side
"""

import os
import resource
import sys
import time
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.checks.face import FaceEngine  # noqa: E402
from app.config import Settings  # noqa: E402

RUNS = 5


def peak_mb() -> float:
    kb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return kb / 1024 if sys.platform != "darwin" else kb / 1024 / 1024


def load(path: str) -> np.ndarray:
    img = cv2.imdecode(np.frombuffer(Path(path).read_bytes(), np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        raise SystemExit(f"could not read {path}")
    return img


def measure(engine: FaceEngine, doc, selfie, label: str) -> None:
    engine.verify(doc, selfie)  # warm-up
    walls, cpus = [], []
    for _ in range(RUNS):
        w0, c0 = time.perf_counter(), time.process_time()
        v = engine.verify(doc, selfie)
        walls.append(time.perf_counter() - w0)
        cpus.append(time.process_time() - c0)
    w, c = sorted(walls)[RUNS // 2], sorted(cpus)[RUNS // 2]
    print(f"{label:<14} time {w:5.2f} s   CPU {c:5.2f} s   cores busy {c / w:4.1f}   -> {v['decision']} ({v.get('score')})")


def main() -> None:
    args = sys.argv[1:]
    if len(args) != 2:
        raise SystemExit("usage: python scripts/bench_cpu.py id_photo.jpg selfie.jpg")
    s = Settings()
    print(f"machine: {os.cpu_count()} CPU threads, OpenCV {cv2.__version__}")
    base = peak_mb()
    t0 = time.perf_counter()
    engine = FaceEngine(s.models_dir, s.yunet_model, s.sface_model, s.scrfd_model, s.auraface_model)
    if not engine.combined:
        raise SystemExit(f"models not all loaded: {engine.status()} (run scripts/download_models.py)")
    print(f"model loading: {time.perf_counter() - t0:.1f} s, memory {peak_mb() - base:.0f} MB on top of Python ({base:.0f} MB)")

    doc = load(args[0])
    selfie = load(args[1])
    print(f"images: {doc.shape[1]}x{doc.shape[0]} and {selfie.shape[1]}x{selfie.shape[0]}, median of {RUNS} runs:")

    cv2.setNumThreads(os.cpu_count() or 1)
    measure(engine, doc, selfie, "all cores")
    cv2.setNumThreads(1)
    measure(engine, doc, selfie, "1 core")
    print(f"peak memory of this process: {peak_mb():.0f} MB")


if __name__ == "__main__":
    main()
