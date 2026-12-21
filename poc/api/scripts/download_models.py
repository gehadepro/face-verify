"""Download the face models: YuNet + SFace (OpenCV Zoo) and SCRFD + AuraFace v1 (fal/AuraFace-v1, Hugging Face).

Usage:  python scripts/download_models.py [models_dir]
Licences: YuNet = MIT, SFace = Apache-2.0, SCRFD + AuraFace v1 = Apache-2.0 (check the model cards again before
production use). About 320 MB in total, most of it AuraFace (glintr100.onnx).
"""

import sys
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


if __name__ == "__main__":
    main()
