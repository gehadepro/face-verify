"""Download the face models: YuNet + SFace (OpenCV Zoo) and SCRFD + AuraFace v1 (fal/AuraFace-v1, Hugging Face).

Usage:  python scripts/download_models.py [models_dir]
Licences: YuNet = MIT, SFace = Apache-2.0, SCRFD + AuraFace v1 = Apache-2.0 (check the model cards again before
production use). About 320 MB in total, most of it AuraFace (glintr100.onnx).

Also Google MediaPipe (Apache-2.0: library and face model), about 22 MB, for the live check. It runs in the visitor's
browser, not here. Fixed version, checked against known checksums.
"""

import gzip
import hashlib
import io
import sys
import tarfile
import urllib.request
from pathlib import Path

ZOO = "https://github.com/opencv/opencv_zoo/raw/main/models"
AURA = "https://huggingface.co/fal/AuraFace-v1/resolve/main"
MODELS = {
    "face_detection_yunet_2023mar.onnx": f"{ZOO}/face_detection_yunet/face_detection_yunet_2023mar.onnx",
    "face_recognition_sface_2021dec.onnx": f"{ZOO}/face_recognition_sface/face_recognition_sface_2021dec.onnx",
    "scrfd_10g_bnkps.onnx": f"{AURA}/scrfd_10g_bnkps.onnx",
    "glintr100.onnx": f"{AURA}/glintr100.onnx",
}

LIVE_VERSION = "1.5.0"  # same as LIVE_VERSION in app/main.py
LIVE_PACKAGE = (f"https://registry.npmjs.org/@mediapipe/tasks-vision/-/tasks-vision-{LIVE_VERSION}.tgz",
                "a7c5ae711487d0d68b30d8d725d8fd468f89b3573a80d37d22879cab57db1350")
LIVE_MODEL = ("https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task",
              "64184e229b263107bc2b804c6625db1341ff2bb731874b0bcc2fe6544e0bc9ff")
LIVE_MEMBERS = ("vision_bundle.mjs", "wasm/vision_wasm_internal.js", "wasm/vision_wasm_internal.wasm", "LICENSE", "NOTICE")


def fetch_checked(url: str, sha256: str) -> bytes:
    print(f"get     {url}")
    data = urllib.request.urlopen(url, timeout=120).read()
    if hashlib.sha256(data).hexdigest() != sha256:
        raise ValueError(f"checksum of {url} is not the expected one")
    return data


def get_live_check(target: Path) -> None:
    folder = target / "mediapipe" / LIVE_VERSION
    if (folder / "face_landmarker.task").is_file():  # written last, so everything is there
        print(f"exists  {folder}")
        return
    package, model = fetch_checked(*LIVE_PACKAGE), fetch_checked(*LIVE_MODEL)
    folder.mkdir(parents=True, exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(package)) as tar:
        for member in LIVE_MEMBERS:
            data, name = tar.extractfile(f"package/{member}").read(), member.split("/")[-1]
            (folder / name).write_bytes(data)
            if name.endswith((".js", ".mjs", ".wasm")):
                (folder / f"{name}.gz").write_bytes(gzip.compress(data, 9))
    (folder / "face_landmarker.task").write_bytes(model)
    print(f"saved   {folder}")


def main() -> None:
    target = Path(sys.argv[1] if len(sys.argv) > 1 else "models")
    target.mkdir(parents=True, exist_ok=True)
    for name, url in MODELS.items():
        dest = target / name
        if dest.is_file() and dest.stat().st_size > 10_000:
            print(f"exists  {dest}")
            continue
        print(f"get     {url}")
        tmp = dest.with_suffix(".part")
        urllib.request.urlretrieve(url, tmp)
        if tmp.stat().st_size < 10_000:
            tmp.unlink()
            raise SystemExit(f"Download of {name} looks wrong (too small). Fetch it manually from {url}")
        tmp.replace(dest)
        print(f"saved   {dest} ({dest.stat().st_size // 1024} KB)")
    try:
        get_live_check(target)
    except Exception as exc:  # the page works without it: the camera button stays hidden
        print(f"Live check files not installed ({type(exc).__name__}: {exc})")


if __name__ == "__main__":
    main()
