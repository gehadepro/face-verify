import sys
from pathlib import Path

import cv2
import numpy as np
import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import Settings  # noqa: E402
from app.main import create_app  # noqa: E402

SUBMITTER = {"X-API-Key": "test-submitter"}
REVIEWER = {"X-API-Key": "test-reviewer", "X-Reviewer": "alice"}


@pytest.fixture
def settings(tmp_path):
    return Settings(
        database_url=f"sqlite:///{tmp_path / 'test.db'}",
        storage_dir=str(tmp_path / "evidence"),
        evidence_key=Fernet.generate_key().decode(),
        fingerprint_secret="test-fingerprint-secret",
        api_key="test-submitter",
        reviewer_key="test-reviewer",
        models_dir=str(tmp_path / "no-models"),  # face/liveness report "not_available"
        id_reader=False,                          # no PaddleOCR in tests: /app/read-id answers 503
        _env_file=None,
    )


@pytest.fixture
def client(settings):
    with TestClient(create_app(settings)) as c:
        yield c


def jpeg(width: int, height: int, seed: int = 0) -> bytes:
    """Random noise image: sharp, mid brightness, little glare -> passes quality checks."""
    rng = np.random.default_rng(seed)
    img = rng.integers(0, 256, size=(height, width, 3), dtype=np.uint8)
    ok, buf = cv2.imencode(".jpg", img)
    assert ok
    return buf.tobytes()


def blurry_jpeg(width: int = 1000, height: int = 700) -> bytes:
    img = np.full((height, width, 3), 128, dtype=np.uint8)
    ok, buf = cv2.imencode(".jpg", img)
    assert ok
    return buf.tobytes()
