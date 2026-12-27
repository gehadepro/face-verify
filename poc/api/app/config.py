from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """All settings come from environment variables (or a .env file)."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "sqlite:///./poc.db"
    storage_dir: str = "./data/evidence"

    # Fernet key used to encrypt evidence files and extracted document fields at rest.
    # Generate: python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
    evidence_key: str = ""
    # Secret for HMAC document fingerprints (duplicate detection). Any long random string.
    fingerprint_secret: str = ""

    # POC-level access control: one key for submitters/testers, one for reviewers.
    api_key: str = "dev-submitter-key"
    reviewer_key: str = "dev-reviewer-key"
    # Tester page (/): empty = anyone with the link can use it; set it to ask colleagues for a code once.
    tester_code: str = ""

    # Models (see scripts/download_models.py)
    models_dir: str = "./models"
    yunet_model: str = "face_detection_yunet_2023mar.onnx"
    sface_model: str = "face_recognition_sface_2021dec.onnx"
    scrfd_model: str = "scrfd_10g_bnkps.onnx"       # AuraFace's face finder; absent -> SFace only
    auraface_model: str = "glintr100.onnx"           # AuraFace v1 matcher; absent -> SFace only
    face_calibration: str = ""                       # empty -> app/checks/face_calibration.json
    liveness_model: str = "minifasnet_v2_80x80.onnx"  # optional; absent -> liveness "not_available"
    # ID card reading (PaddleOCR, requirements-id.txt); false or not installed -> /app/read-id answers 503
    id_reader: bool = True

    # Testing only: save the tester page's photos to a SharePoint folder (app/sharepoint_save.py, setup in README).
    # Off while any of these is empty. Set them as Codespaces secrets, never in git.
    sp_tenant_id: str = ""
    sp_client_id: str = ""
    sp_client_secret: str = ""
    sp_site_id: str = ""
    sp_folder: str = "Doc - Face Verification Test"  # in the site's Shared Documents

    # Quality thresholds (starting points, tune on real test captures)
    min_doc_short_side: int = 600
    min_selfie_short_side: int = 480
    blur_threshold: float = 60.0
    min_brightness: float = 40.0
    max_brightness: float = 220.0
    max_glare_fraction: float = 0.05

    min_age: int = 18
    max_upload_bytes: int = 10 * 1024 * 1024


@lru_cache
def get_settings() -> Settings:
    return Settings()
