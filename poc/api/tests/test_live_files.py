"""The files behind the tester page's live check. The check itself runs in the browser (app/static/live_check.js)."""
import gzip
import hashlib
import io
import sys
import tarfile
from pathlib import Path

import pytest

from app.main import LIVE_FILES, LIVE_VERSION

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import download_models as dl  # noqa: E402


def install(settings):
    folder = Path(settings.models_dir) / "mediapipe" / LIVE_VERSION
    folder.mkdir(parents=True)
    for name in LIVE_FILES:
        (folder / name).write_bytes(b"content of " + name.encode())
    return folder


def test_camera_button_only_when_the_files_are_there(client, settings):
    assert 'LIVE_FILES = "";' in client.get("/").text
    folder = install(settings)
    page = client.get("/").text
    assert f'LIVE_FILES = "app/live/{LIVE_VERSION}/";' in page and "{{" not in page
    (folder / "face_landmarker.task").unlink()
    assert 'LIVE_FILES = "";' in client.get("/").text


def test_page_may_only_connect_to_our_server(client):
    assert client.get("/").headers["content-security-policy"] == "connect-src 'self'"


def test_only_listed_files_are_served(client, settings):
    folder = install(settings)
    for name, kind in LIVE_FILES.items():
        r = client.get(f"/app/live/{LIVE_VERSION}/{name}")
        assert r.status_code == 200 and r.content == b"content of " + name.encode() and r.headers["content-type"].startswith(kind)
    (folder / "secret.txt").write_text("x")
    (Path(settings.models_dir) / "secret.onnx").write_text("x")
    for bad in (f"{LIVE_VERSION}/secret.txt", "0.0.1/vision_bundle.mjs", f"{LIVE_VERSION}/..%2F..%2Fsecret.onnx", "../secret.onnx"):
        assert client.get(f"/app/live/{bad}").status_code == 404
    for name in ("live_check.js", "my_checks.js"):
        r = client.get(f"/app/static/{name}")
        assert r.status_code == 200 and r.headers["content-type"].startswith("text/javascript")
    for bad in ("main.py", "..%2Fmain.py", "..%2F..%2F.env"):
        assert client.get(f"/app/static/{bad}").status_code == 404


def test_packed_copy_is_used(client, settings):
    folder = install(settings)
    (folder / "vision_wasm_internal.wasm.gz").write_bytes(gzip.compress(b"packed"))
    url = f"/app/live/{LIVE_VERSION}/vision_wasm_internal.wasm"
    r = client.get(url, headers={"Accept-Encoding": "gzip"})
    assert r.headers["content-encoding"] == "gzip" and r.content == b"packed" and r.headers["content-type"] == "application/wasm"
    r = client.get(url, headers={"Accept-Encoding": "identity"})
    assert "content-encoding" not in r.headers and r.content != b"packed"


def test_download_checks_and_unpacks(tmp_path, monkeypatch):
    assert dl.LIVE_VERSION == LIVE_VERSION
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for m in dl.LIVE_MEMBERS:
            info = tarfile.TarInfo(f"package/{m}")
            info.size = len(m)
            tar.addfile(info, io.BytesIO(m.encode()))
    web = {"pkg": buf.getvalue(), "model": b"the model"}
    monkeypatch.setattr(dl.urllib.request, "urlopen", lambda url, timeout: io.BytesIO(web[url]))
    monkeypatch.setattr(dl, "LIVE_PACKAGE", ("pkg", "0" * 64))
    monkeypatch.setattr(dl, "LIVE_MODEL", ("model", hashlib.sha256(web["model"]).hexdigest()))
    with pytest.raises(ValueError, match="checksum"):
        dl.get_live_check(tmp_path)
    assert not (tmp_path / "mediapipe").exists()

    monkeypatch.setattr(dl, "LIVE_PACKAGE", ("pkg", hashlib.sha256(web["pkg"]).hexdigest()))
    dl.get_live_check(tmp_path)
    folder = tmp_path / "mediapipe" / LIVE_VERSION
    assert {f for f in LIVE_FILES} <= {p.name for p in folder.iterdir()} and (folder / "LICENSE").is_file()
    assert gzip.decompress((folder / "vision_wasm_internal.wasm.gz").read_bytes()) == (folder / "vision_wasm_internal.wasm").read_bytes()
    monkeypatch.setattr(dl.urllib.request, "urlopen", None)       # the second start downloads nothing
    dl.get_live_check(tmp_path)
