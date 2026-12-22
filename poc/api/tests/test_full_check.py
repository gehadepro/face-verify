"""Full check (selfie + ID front + optional back), with stand-ins for the face models and the reader.
Invented numbers only."""
import datetime as dt

from conftest import REVIEWER, jpeg

from app import full_check
from app.checks.id_rules import COUNTRIES, egypt, luhn, read_card

TODAY = dt.date(2026, 12, 22)
EGY = "جمهورية مصر العربية"


def finish(body, ok):
    return next(body + str(k) for k in range(10) if ok(body + str(k)))


EG = finish("2900101010001", egypt)          # born 1990-01-01
EG2 = finish("2900101010002", egypt)         # another person, same birthday
KID = finish("3150101010001", egypt)         # born 2015-01-01


def card(lines):
    """what IdReader.read returns for these text lines"""
    r = read_card(lines)
    c = r["country"]
    return {**r, "country_name": COUNTRIES[c]["name"] if c else None, "rules_tested_on_real_cards": True,
            "has_check_digit": bool(c and COUNTRIES[c]["check"]), "lines": [{"text": t, "confidence": 0.9} for t in lines],
            "turned_degrees": 0, "ms": 5}


def status(checks):
    return {c["name"]: c["status"] for c in checks}


def run(front, back=None, face="match"):
    checks = [full_check.face_check({"decision": face, "reason": "x"})]
    idc, facts = full_check.id_checks(card(front), card(back) if back else None, 18, TODAY)
    checks += idc
    return full_check.summarise(checks)[0], status(checks), facts


def test_everything_matches():
    s, st, facts = run([EGY, EG, "تاريخ الميلاد", "1990/01/01"], [EG])
    assert s == "ok" and st == {"Face": "pass", "Country": "pass", "ID number": "pass", "Front and back": "pass",
                                "Age 18+": "pass", "Card details": "pass"}
    assert facts["decoded"]["birth_date"] == "1990-01-01"


def test_back_is_optional():
    s, st, _ = run([EGY, EG])
    assert s == "ok" and "Front and back" not in st and st["Card details"] == "note"   # nothing printed to compare


def test_face_problems():
    assert run([EGY, EG], face="no_match")[0] == "review"
    assert run([EGY, EG], face="review")[0] == "review"
    assert run([EGY, EG], face="retry")[0] == "retake"


def test_card_not_readable_means_retake():
    s, st, _ = run(["blurry", "nothing"])
    assert s == "retake" and st["Country"] == "retake"
    s, st, _ = run([EGY, EG[:-1] + str((int(EG[-1]) + 1) % 10)])      # number fails its check
    assert s == "retake" and st["ID number"] == "retake"


def test_front_and_back_numbers_differ():
    s, st, _ = run([EGY, EG], [EG2])
    assert s == "review" and st["Front and back"] == "review"


def test_back_stands_in_when_front_number_unreadable():
    s, st, facts = run([EGY, "رقم غير واضح"], [EG])
    assert st["ID number"] == "pass" and facts["number_source"] == "back" and facts["number"] == EG
    assert st["Front and back"] == "note" and s == "ok"


def test_under_18():
    s, st, _ = run([EGY, KID])
    assert s == "review" and st["Age 18+"] == "review"


def test_birth_year_only_borderline():
    ae = finish("78420080000001", luhn)                   # UAE, born 2008: 17 or 18 on 2026-12-22
    s, st, _ = run(["United Arab Emirates", ae])
    assert st["Age 18+"] == "review"
    ae_old = finish("78419900000001", luhn)
    assert run(["United Arab Emirates", ae_old])[1]["Age 18+"] == "pass"


def test_printed_date_misread_is_only_a_note():
    s, st, _ = run([EGY, EG, "تاريخ الميلاد", "1996/01/01"])          # printed date reads differently
    assert st["Card details"] == "note" and s == "ok"


def test_no_check_digit_country_is_a_note():
    s, st, _ = run(["الجمهورية التونسية", "01234567"])
    assert st["ID number"] == "note" and st["Age 18+"] == "note" and s == "ok"


# ---------------------------------------------------------------- the endpoint


class FakeFace:
    available = True

    def verify(self, doc, selfie):
        return {"decision": "match", "reason": "same", "score": 4.0, "match_from": 3.12, "review_from": 2.2}

    def status(self):
        return {}


class FakeReader:
    available, enabled, error = True, True, None

    def status(self):
        return {"enabled": True, "installed": True, "ready": True, "error": None}

    def read(self, img):          # the front is 800 px wide, the back 820
        return card([EGY, EG] if img.shape[1] == 800 else [EG])


def files(back=True):
    f = {"selfie": ("s.jpg", jpeg(640, 480, 1), "image/jpeg"), "id_front": ("f.jpg", jpeg(800, 500, 2), "image/jpeg")}
    if back:
        f["id_back"] = ("b.jpg", jpeg(820, 500, 3), "image/jpeg")
    return f


def test_endpoint_needs_models_and_key(client):
    assert client.post("/v1/full-check", files=files()).status_code == 401
    assert client.post("/app/full-check", files=files()).status_code == 503       # no face models in tests


def test_endpoint_runs_and_audit_has_no_number(client):
    client.app.state.face, client.app.state.id_reader = FakeFace(), FakeReader()
    r = client.post("/app/full-check", files=files())
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["summary"] == "ok" and body["summary_text"] == "Everything matches"
    assert body["id"]["number"] == EG and len(body["checks"]) == 6
    r = client.post("/app/full-check", files=files(back=False))
    assert r.status_code == 200 and "Front and back" not in {c["name"] for c in r.json()["checks"]}
    log = client.get("/audit", headers=REVIEWER).json()
    assert [a for a in log if a["action"] == "full_check"] and EG not in str(log)
