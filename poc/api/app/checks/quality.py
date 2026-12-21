"""Image decoding, metadata stripping and capture-quality checks."""

import io

import cv2
import numpy as np
from PIL import Image, ImageOps

from . import CheckResult, failed, passed

Image.MAX_IMAGE_PIXELS = 40_000_000  # guard against decompression bombs
ALLOWED_FORMATS = {"JPEG", "PNG", "WEBP"}


def load_upload(data: bytes) -> np.ndarray:
    """Decode an uploaded image (JPEG/PNG/WEBP), apply EXIF orientation, return BGR array. Raises ValueError."""
    try:
        with Image.open(io.BytesIO(data)) as probe:
            fmt = probe.format
            probe.verify()
        if fmt not in ALLOWED_FORMATS:
            raise ValueError(f"unsupported image format {fmt}")
        with Image.open(io.BytesIO(data)) as img:
            img = ImageOps.exif_transpose(img).convert("RGB")
            return np.ascontiguousarray(np.array(img)[:, :, ::-1])
    except ValueError:
        raise
    except Exception as exc:  # PIL raises many exception types for bad files
        raise ValueError(f"not a readable image: {exc}") from exc


def encode_jpeg(bgr: np.ndarray) -> bytes:
    """Re-encode as JPEG. This drops all metadata (EXIF GPS, device info)."""
    ok, buf = cv2.imencode(".jpg", bgr, [cv2.IMWRITE_JPEG_QUALITY, 92])
    if not ok:
        raise ValueError("could not encode image")
    return buf.tobytes()


def decode_jpeg(data: bytes) -> np.ndarray:
    img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError("stored evidence could not be decoded")
    return img


def assess_quality(bgr: np.ndarray, kind: str, settings) -> list[CheckResult]:
    h, w = bgr.shape[:2]
    is_selfie = kind == "selfie"
    min_side = settings.min_selfie_short_side if is_selfie else settings.min_doc_short_side
    prefix = f"quality_{kind}"
    results: list[CheckResult] = []

    if min(h, w) < min_side:
        results.append(failed(f"{prefix}_resolution", "retry", f"Image too small ({w}x{h}); short side must be >= {min_side}px"))
    else:
        results.append(passed(f"{prefix}_resolution", width=w, height=h))

    # Measure on a normalized size so thresholds don't depend on camera resolution.
    scale = 1000 / max(h, w)
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    if scale < 1:
        gray = cv2.resize(gray, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)

    sharpness = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    r = passed(f"{prefix}_sharpness") if sharpness >= settings.blur_threshold else failed(
        f"{prefix}_sharpness", "retry", "Image looks blurry; hold the camera steady and refocus"
    )
    r.score = round(sharpness, 1)
    results.append(r)

    brightness = float(gray.mean())
    if brightness < settings.min_brightness:
        r = failed(f"{prefix}_exposure", "retry", "Image is too dark")
    elif brightness > settings.max_brightness:
        r = failed(f"{prefix}_exposure", "retry", "Image is overexposed")
    else:
        r = passed(f"{prefix}_exposure")
    r.score = round(brightness, 1)
    results.append(r)

    if not is_selfie:
        glare = float((gray >= 250).mean())
        r = passed(f"{prefix}_glare") if glare <= settings.max_glare_fraction else failed(
            f"{prefix}_glare", "retry", "Strong glare on the document; tilt it away from the light"
        )
        r.score = round(glare, 4)
        results.append(r)
    return results
