from pathlib import Path

from conftest import REVIEWER, SUBMITTER, blurry_jpeg, jpeg

VALID = {"full_name": "Test Person", "document_number": "1000000008",
         "date_of_birth": "1995-03-01", "expiry_date": "2030-01-01"}


def new_saudi_session(client, fields=VALID, doc=None, selfie=None, label="genuine"):
    s = client.post("/sessions", json={"document_type": "saudi_national_id", "test_label": label},
                    headers=SUBMITTER).json()
    sid = s["id"]
    for kind, data in (("doc_front", doc or jpeg(1000, 700, 1)), ("selfie", selfie or jpeg(800, 600, 2))):
        r = client.post(f"/sessions/{sid}/evidence", data={"kind": kind},
                        files={"file": ("x.jpg", data, "image/jpeg")}, headers=SUBMITTER)
        assert r.status_code == 201, r.text
    if fields is not None:
        r = client.put(f"/sessions/{sid}/fields", json={"fields": fields, "source": "typed"}, headers=SUBMITTER)
        assert r.status_code == 200, r.text
    return sid


def run(client, sid):
    r = client.post(f"/sessions/{sid}/run", headers=SUBMITTER)
    assert r.status_code == 200, r.text
    return r.json()


def checks(result):
    return {c["name"]: c for c in result["checks"]}


def test_auth_required(client):
    assert client.get("/sessions").status_code == 401
    assert client.get("/sessions", headers={"X-API-Key": "wrong"}).status_code == 401
    assert client.get("/audit", headers=SUBMITTER).status_code == 403


def test_health_reports_missing_models(client):
    h = client.get("/health").json()
    assert h["status"] == "ok" and h["face_models"] is False and h["liveness_model"] is False
    assert h["face"] == {"sface": False, "auraface": False, "combined": False, "calibration": True}


def test_face_verify_needs_key_and_models(client):
    files = {"id_photo": ("a.jpg", jpeg(600, 800, 1), "image/jpeg"), "selfie": ("b.jpg", jpeg(640, 480, 2), "image/jpeg")}
    assert client.post("/v1/face/verify", files=files).status_code == 401
    r = client.post("/v1/face/verify", files=files, headers=SUBMITTER)
    assert r.status_code == 503  # the test settings point at an empty models folder


def test_tester_page_needs_no_api_key(client):
    page = client.get("/")
    assert page.status_code == 200 and "Face check" in page.text
    files = {"id_photo": ("a.jpg", jpeg(600, 800, 1), "image/jpeg"), "selfie": ("b.jpg", jpeg(640, 480, 2), "image/jpeg")}
    assert client.post("/app/verify", files=files).status_code == 503  # reached the check: no key asked


def test_tester_page_access_code(settings):
    from fastapi.testclient import TestClient
    from app.main import create_app

    settings.tester_code = "secret-code"
    files = lambda: {"id_photo": ("a.jpg", jpeg(600, 800, 1), "image/jpeg"),  # noqa: E731
                     "selfie": ("b.jpg", jpeg(640, 480, 2), "image/jpeg")}
    with TestClient(create_app(settings)) as c:
        assert c.post("/app/verify", files=files()).status_code == 401
        assert c.post("/app/verify", files=files(), headers={"X-Tester-Code": "wrong"}).status_code == 401
        assert c.post("/app/verify", files=files(), headers={"X-Tester-Code": "secret-code"}).status_code == 503


def test_id_reader_off_gives_503(client):
    h = client.get("/health").json()
    assert h["id_reader"]["enabled"] is False
    f = {"id_photo": ("a.jpg", jpeg(800, 500, 1), "image/jpeg")}
    assert client.post("/v1/id/read", files=f).status_code == 401
    r = client.post("/app/read-id", files=f)
    assert r.status_code == 503 and "ID_READER=false" in r.json()["detail"]


class FakeReader:
    """Stands in for PaddleOCR: returns what IdReader.read would, for an invented Egyptian card."""
    available, enabled, error = True, True, None

    def status(self):
        return {"enabled": True, "installed": True, "ready": True, "error": None}

    def read(self, img):
        from app.checks.id_rules import read_card
        lines = ["جمهورية مصر العربية", "29001010100019"]
        return {**read_card(lines), "country_name": "Egypt", "rules_tested_on_real_cards": True,
                "has_check_digit": True, "lines": [{"text": t, "confidence": 0.99} for t in lines],
                "turned_degrees": 0, "ms": 5}


def test_tester_read_id_and_audit_has_no_number(client):
    client.app.state.id_reader = FakeReader()
    r = client.post("/app/read-id", files={"id_photo": ("a.jpg", jpeg(800, 500, 1), "image/jpeg")})
    assert r.status_code == 200, r.text
    assert r.json()["country"] == "EGY" and r.json()["country_name"] == "Egypt"
    assert client.post("/app/read-id", files={"id_photo": ("a.jpg", b"not an image", "image/jpeg")}).status_code == 400
    log = client.get("/audit", headers=REVIEWER).json()
    reads = [a for a in log if a["action"] == "id_read"]
    assert reads and set(reads[0]["details"]) == {"country", "status", "corrected", "ms"}
    assert "29001010100019" not in str(log)


def test_happy_path_goes_to_review_then_verified(client):
    sid = new_saudi_session(client)
    result = run(client, sid)
    assert result["decision"] == "manual_review"
    assert result["status"] == "pending_review"
    c = checks(result)
    assert c["id_number_checksum"]["status"] == "pass"
    assert c["face_similarity"]["status"] == "not_available"
    assert "fields" not in result  # submitter never sees personal data

    detail = client.get(f"/sessions/{sid}", headers=REVIEWER).json()
    assert detail["fields"]["document_number"] == "1000000008"

    r = client.post(f"/sessions/{sid}/review", json={"decision": "verified", "reason": "Looks consistent"},
                    headers=REVIEWER)
    assert r.json()["status"] == "verified"
    actions = [a["action"] for a in client.get(f"/audit?session_id={sid}", headers=REVIEWER).json()]
    assert {"session_created", "evidence_uploaded", "fields_submitted", "checks_run", "review_decision"} <= set(actions)


def test_bad_checksum_retry(client):
    sid = new_saudi_session(client, fields={**VALID, "document_number": "1000000009"})
    assert run(client, sid)["decision"] == "retry"


def test_expired_rejected(client):
    sid = new_saudi_session(client, fields={**VALID, "expiry_date": "2020-01-01"})
    assert run(client, sid)["decision"] == "reject"


def test_blurry_retry(client):
    sid = new_saudi_session(client, doc=blurry_jpeg())
    result = run(client, sid)
    assert result["decision"] == "retry"
    assert checks(result)["quality_doc_front_sharpness"]["status"] == "fail"


def test_missing_fields_and_selfie(client):
    s = client.post("/sessions", json={"document_type": "saudi_national_id"}, headers=SUBMITTER).json()
    result = run(client, s["id"])
    c = checks(result)
    assert result["decision"] == "retry"
    assert c["evidence_selfie"]["status"] == "fail"
    assert c["fields_submitted"]["status"] == "fail"


def test_duplicate_document_flagged(client):
    run(client, new_saudi_session(client))
    result = run(client, new_saudi_session(client))
    assert checks(result)["duplicate_document"]["status"] == "fail"
    assert result["decision"] == "manual_review"


def test_non_image_rejected(client):
    s = client.post("/sessions", json={"document_type": "passport", "issuing_country": "SAU"},
                    headers=SUBMITTER).json()
    r = client.post(f"/sessions/{s['id']}/evidence", data={"kind": "passport_page"},
                    files={"file": ("x.jpg", b"not an image", "image/jpeg")}, headers=SUBMITTER)
    assert r.status_code == 400
    r = client.post(f"/sessions/{s['id']}/evidence", data={"kind": "doc_front"},
                    files={"file": ("x.jpg", jpeg(1000, 700), "image/jpeg")}, headers=SUBMITTER)
    assert r.status_code == 400  # wrong kind for a passport


def test_evidence_encrypted_and_deletable(client, settings):
    sid = new_saudi_session(client)
    files = list(Path(settings.storage_dir).rglob("*.jpg"))
    assert len(files) == 2
    assert not files[0].read_bytes().startswith(b"\xff\xd8")  # not a plain JPEG on disk

    detail = client.get(f"/sessions/{sid}", headers=REVIEWER).json()
    eid = detail["evidence"][0]["id"]
    img = client.get(f"/sessions/{sid}/evidence/{eid}", headers=REVIEWER)
    assert img.status_code == 200 and img.content.startswith(b"\xff\xd8")
    assert client.get(f"/sessions/{sid}/evidence/{eid}", headers=SUBMITTER).status_code == 403

    r = client.delete(f"/sessions/{sid}/evidence", headers=REVIEWER).json()
    assert sorted(r["deleted"]) == ["doc_front", "selfie"]
    assert list(Path(settings.storage_dir).rglob("*.jpg")) == []
    assert client.get(f"/sessions/{sid}", headers=REVIEWER).json()["fields"] is None


def test_copilot_corrections_tracked(client):
    s = client.post("/sessions", json={"document_type": "saudi_national_id"}, headers=SUBMITTER).json()
    r = client.put(f"/sessions/{s['id']}/fields", headers=SUBMITTER, json={
        "fields": VALID, "source": "copilot_manual",
        "extracted": {"full_name": "Test Person", "document_number": "1000000006"},
        "copilot_raw": "{}",
    })
    assert r.json()["corrected_fields"] == ["document_number"]


def test_report(client):
    sid = new_saudi_session(client)
    run(client, sid)
    rows = client.get("/report", headers=REVIEWER).json()
    assert rows[0]["session_id"] == sid
    assert rows[0]["test_label"] == "genuine"
    assert rows[0]["automated_decision"] == "manual_review"
