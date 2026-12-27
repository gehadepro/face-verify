"""SharePoint saving, against a fake Microsoft server (no network)."""
import io
import re

import httpx
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.main import create_app
from app.sharepoint_save import SharePointSaver
from conftest import REVIEWER, SUBMITTER, jpeg
from test_full_check import EG, FakeFace, FakeReader, files

NAME = re.compile(r"^\d{4}-\d\d-\d\d_\d{6}_(EGY|XX)_[0-9a-f]{6}_(valid|invalid)_(selfie|id_front|id_back|id_card)\.jpg$")


class FakeMicrosoft:
    def __init__(self, statuses=(), token_status=200):
        self.saved, self.tokens, self.puts = {}, 0, 0
        self.statuses, self.token_status = list(statuses), token_status

    def __call__(self, request):
        if request.url.host == "login.microsoftonline.com":
            self.tokens += 1
            if self.token_status != 200:
                return httpx.Response(self.token_status, json={"error": "invalid_client"})
            return httpx.Response(200, json={"access_token": "tok", "expires_in": 3600})
        assert request.method == "PUT" and request.headers["Authorization"] == "Bearer tok"
        self.puts += 1
        status = self.statuses.pop(0) if self.statuses else 201
        if status == 201:
            path = request.url.path
            assert path.startswith("/v1.0/sites/site-id/drive/root:/Test Folder/") and path.endswith(":/content")
            self.saved[path.split("/")[-2].rstrip(":")] = request.content
        return httpx.Response(status, json={})


@pytest.fixture
def sp_settings(settings):
    return settings.model_copy(update={"sp_tenant_id": "t", "sp_client_id": "c", "sp_client_secret": "s3cret",
                                       "sp_site_id": "site-id", "sp_folder": "Test Folder"})


@pytest.fixture
def on(sp_settings):
    """A client with saving on, talking to the fake server."""
    fake = FakeMicrosoft()
    with TestClient(create_app(sp_settings)) as c:
        c.app.state.saver.close()
        c.app.state.saver = SharePointSaver(sp_settings, transport=httpx.MockTransport(fake), waits=(0, 0, 0))
        c.app.state.face, c.app.state.id_reader = FakeFace(), FakeReader()
        yield c, fake


def kinds(fake):
    return {NAME.match(n).group(3): NAME.match(n).group(2) for n in fake.saved}


def test_full_check_saves_every_photo(on):
    c, fake = on
    assert c.post("/app/full-check", files=files()).status_code == 200
    assert kinds(fake) == {"selfie": "valid", "id_front": "valid", "id_back": "valid"}
    assert len({n[:28] for n in fake.saved}) == 1 and fake.tokens == 1      # same check, same start; token reused
    sizes = {NAME.match(n).group(3): Image.open(io.BytesIO(b)).size for n, b in fake.saved.items()}
    assert sizes == {"selfie": (640, 480), "id_front": (800, 500), "id_back": (820, 500)}
    log = c.get("/audit", headers=REVIEWER).json()
    assert [a["details"] for a in log if a["action"] == "sharepoint_save"] == [{"saved": 3, "failed": 0}]
    assert EG not in str(fake.saved.keys())


def test_face_and_id_tabs_save_with_the_right_label(on):
    c, fake = on
    two = {"id_photo": ("i.jpg", jpeg(800, 500), "image/jpeg"), "selfie": ("s.jpg", jpeg(640, 480), "image/jpeg")}
    assert c.post("/app/verify", files=two).status_code == 200
    assert kinds(fake) == {"selfie": "valid", "id_front": "valid"}

    fake.saved.clear()
    c.app.state.face.verify = lambda doc, selfie: {"decision": "no_match"}
    assert c.post("/app/verify", files=two).status_code == 200
    assert kinds(fake) == {"selfie": "invalid", "id_front": "invalid"}


def test_id_tab_label(on):
    c, fake = on
    result = {"country": None, "status": "none", "ms": 1}
    c.app.state.id_reader.read = lambda img: result
    one = {"id_photo": ("i.jpg", jpeg(800, 500), "image/jpeg")}
    assert c.post("/app/read-id", files=one).status_code == 200
    assert kinds(fake) == {"id_card": "invalid"} and "_XX_" in next(iter(fake.saved))
    fake.saved.clear()
    result.update(country="EGY", status="valid")
    assert c.post("/app/read-id", files=one).status_code == 200
    assert kinds(fake) == {"id_card": "valid"} and "_EGY_" in next(iter(fake.saved))


def test_hidden_photo_data_is_removed(on):
    c, fake = on
    img, exif, buf = Image.new("RGB", (800, 500), "white"), Image.Exif(), io.BytesIO()
    exif[0x010F] = "PhoneMaker"
    img.save(buf, "JPEG", exif=exif)
    assert b"PhoneMaker" in buf.getvalue()
    assert c.post("/app/read-id", files={"id_photo": ("i.jpg", buf.getvalue(), "image/jpeg")}).status_code == 200
    assert len(fake.saved) == 1 and b"PhoneMaker" not in next(iter(fake.saved.values()))


def test_retries_then_gives_up_without_hurting_the_visitor(on):
    c, fake = on
    one = {"id_photo": ("i.jpg", jpeg(800, 500), "image/jpeg")}
    fake.statuses = [503, 429, 401]
    assert c.post("/app/read-id", files=one).status_code == 200
    assert len(fake.saved) == 1 and fake.puts == 4 and fake.tokens == 2     # 401 -> a fresh token

    fake.saved.clear()
    fake.statuses = [503] * 4
    assert c.post("/app/read-id", files=one).status_code == 200
    assert not fake.saved and fake.puts == 8
    log = c.get("/audit", headers=REVIEWER).json()
    assert {"saved": 0, "failed": 1} in [a["details"] for a in log if a["action"] == "sharepoint_save"]


def test_wrong_secret_is_not_logged(sp_settings, caplog):
    fake = FakeMicrosoft(token_status=401)
    saver = SharePointSaver(sp_settings, transport=httpx.MockTransport(fake), waits=())
    assert saver.save({"selfie": jpeg(640, 480)}, True, None) == (0, 1)
    assert "s3cret" not in caplog.text and fake.puts == 0
    saver.close()


def test_api_never_saves(on):
    c, fake = on
    assert c.post("/v1/full-check", files=files(), headers=SUBMITTER).status_code == 200
    two = {"id_photo": ("i.jpg", jpeg(800, 500), "image/jpeg"), "selfie": ("s.jpg", jpeg(640, 480), "image/jpeg")}
    assert c.post("/v1/face/verify", files=two, headers=SUBMITTER).status_code == 200
    assert c.post("/v1/id/read", files={"id_photo": two["id_photo"]}, headers=SUBMITTER).status_code == 200
    assert not fake.saved and fake.tokens == 0


def test_page_says_whether_photos_are_saved(client, on):
    off_page, on_page = client.get("/").text, on[0].get("/").text
    assert "nothing is saved there" in off_page and "Our server saved nothing" in off_page
    assert "are saved" in on_page and "othing is saved" not in on_page and "saved nothing" not in on_page
    assert "{{" not in off_page and "{{" not in on_page
    assert client.get("/health").json()["saves_photos"] is False
    assert on[0].get("/health").json()["saves_photos"] is True


@pytest.mark.parametrize("missing", ["sp_tenant_id", "sp_client_id", "sp_client_secret", "sp_site_id", "sp_folder"])
def test_off_when_a_setting_is_missing(sp_settings, missing):
    assert SharePointSaver(sp_settings.model_copy(update={missing: ""})).enabled is False
