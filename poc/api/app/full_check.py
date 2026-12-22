"""Full check: selfie + ID front (+ optional ID back) in, one summary and a list of checks out.

Advisory only: it never approves or rejects anyone. The summary is one of
  ok       "Everything matches"     every check passed (notes allowed)
  review   "A person should look"   something disagrees, or a check could not decide
  retake   "Retake a photo"         a photo could not be used (no face, card not readable)
Each check has a status: pass, note (passed with a limitation, or nothing to check), review or retake.
Nothing is stored. The date inside the ID number counts as the truth; the printed date may be misread.
"""
import datetime as dt

from .checks import id_rules

SUMMARY = {"ok": "Everything matches", "review": "A person should look", "retake": "Retake a photo"}


def _check(name, status, message):
    return {"name": name, "status": status, "message": message}


def _age(decoded, today):
    """(lowest possible age, highest possible age, wording) from the facts in the ID number; (None, None, "")"""
    if decoded.get("birth_date"):
        b = dt.date.fromisoformat(decoded["birth_date"])
        a = today.year - b.year - ((today.month, today.day) < (b.month, b.day))
        return a, a, f"born {b.isoformat()}"
    if decoded.get("birth_year"):
        y = int(decoded["birth_year"])
        return today.year - y - 1, today.year - y, f"born in {y}"     # birthday may or may not have passed
    return None, None, ""


def face_check(v):
    d = v.get("decision")
    if d == "match":
        return _check("Face", "pass", "The selfie and the photo on the ID front are the same person.")
    if d == "review":
        return _check("Face", "review", "Not sure the selfie and the ID photo are the same person: a person should compare them.")
    if d == "no_match":
        return _check("Face", "review", "The selfie and the ID photo look like different people.")
    if d == "retry":
        return _check("Face", "retake", v.get("reason") or "No face found: retake the selfie or the ID front.")
    return _check("Face", "review", "The face check is not available on this server.")


def id_checks(front, back, min_age=18, today=None):
    """front/back: IdReader.read() results (back may be None). Returns (checks, merged facts for display)."""
    today = today or dt.date.today()
    checks, c = [], front["country"]
    if not c:
        checks.append(_check("Country", "retake", "The country could not be recognised on the ID front: retake it upright, sharp, filling the photo."))
        return checks, {"country": None}
    name = front["country_name"]
    checks.append(_check("Country", "pass", f"{name}, recognised from {'the words on the card' if front['how'] == 'words' else 'the format of the ID number'}."))

    # the number: front first; the back can stand in when the front's can't be read
    num, status, fixed = front["number"], front["status"], front.get("corrected_from")
    b_num = b_status = b_fixed = None
    if back is not None:
        b_num, b_status, _, b_fixed = id_rules.number_for([x["text"] for x in back["lines"]], c)
    source = "front"
    if status not in ("valid", "format_only") and b_status in ("valid", "format_only"):
        num, status, fixed, source = b_num, b_status, b_fixed, "back"

    where = "" if source == "front" else " (read on the back; the front's could not be read)"
    if status == "valid" and fixed:
        checks.append(_check("ID number", "note", f"Passes the check after one ٦/٩ fix{where}: the reader read {fixed}. Compare it with the card."))
    elif status == "valid":
        checks.append(_check("ID number", "pass", f"Passes {name}'s check digit{where}."))
    elif status == "format_only":
        checks.append(_check("ID number", "note", f"Right format{where}. {name}'s numbers have no check digit we know, so a misread digit would not be caught."))
    elif status == "invalid":
        checks.append(_check("ID number", "retake", "A number was read but it fails the check: probably a misread digit. Retake the ID photo, sharp and without glare."))
    else:
        checks.append(_check("ID number", "retake", f"No number in {name}'s format was read. Retake the ID photo."))
    ok_number = status in ("valid", "format_only")

    # front vs back
    if back is not None:
        f_ok = front["status"] in ("valid", "format_only")
        b_ok = b_status in ("valid", "format_only")
        if back.get("country") and back["country"] != c:
            checks.append(_check("Front and back", "review", f"The back looks like a card from {back['country_name']}, the front from {name}."))
        elif f_ok and b_ok and b_num == front["number"]:
            checks.append(_check("Front and back", "pass", "The same ID number is on both sides."))
        elif f_ok and b_ok:
            checks.append(_check("Front and back", "review", "The ID numbers on the front and the back are different."))
        else:
            side = "back" if f_ok else "front" if b_ok else "front or the back"
            checks.append(_check("Front and back", "note", f"Could not compare: no valid number was read on the {side}."))

    # facts in the number: age, and the printed card details
    decoded = id_rules.decode(num, c) if ok_number else {}
    printed = dict(front["printed"])
    if back is not None:
        for k, v in back["printed"].items():
            printed[k] = printed.get(k) or v
    low, high, born = _age(decoded, today)
    years = f"{low}" if low == high else f"{low} or {high}"
    if low is None:
        checks.append(_check(f"Age {min_age}+", "note", "Not checked: this country's ID number holds no birth date, or no valid number was read."))
    elif low >= min_age:
        checks.append(_check(f"Age {min_age}+", "pass", f"{years} years old ({born}, from the ID number)."))
    elif high < min_age:
        checks.append(_check(f"Age {min_age}+", "review", f"Under {min_age}: {years} years old ({born}, from the ID number)."))
    else:
        checks.append(_check(f"Age {min_age}+", "review", f"{years} years old ({born}; the number holds only the year): check the birth date on the card."))

    def words(xs):
        return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1]

    compare = id_rules.compare(decoded, printed)
    label = {"birth_date": "birth date", "birth_year": "birth year", "gender": "gender"}
    bad = [label[k] for k, v in compare.items() if v == "mismatch"]
    good = [label[k] for k, v in compare.items() if v == "match"]
    if not compare:
        checks.append(_check("Card details", "note", "Nothing to compare: this country's ID number holds no birth date or gender."))
    elif bad:
        checks.append(_check("Card details", "note", f"The printed {words(bad)} read differently from the ID number. The number counts; the printed text was probably misread."))
    elif good:
        checks.append(_check("Card details", "pass", f"The printed {words(good)} agree{'s' if len(good) == 1 else ''} with the ID number."))
    else:
        checks.append(_check("Card details", "note", "The printed details could not be read, so they were not compared."))

    facts = {"country": c, "country_name": name, "number": num if ok_number else front["number"], "number_status": status,
             "number_source": source, "corrected_from": fixed, "decoded": decoded, "printed": printed, "compare": compare}
    return checks, facts


def summarise(checks):
    s = {c["status"] for c in checks}
    key = "retake" if "retake" in s else "review" if "review" in s else "ok"
    return key, SUMMARY[key]


def run(face, reader, selfie, front_img, back_img=None, min_age=18, today=None):
    """face: FaceEngine, reader: IdReader, images as BGR arrays. Returns the whole result (nothing stored)."""
    v = face.verify(front_img, selfie)
    front = reader.read(front_img)
    back = reader.read(back_img) if back_img is not None else None
    checks = [face_check(v)]
    idc, facts = id_checks(front, back, min_age, today)
    checks += idc
    key, text = summarise(checks)
    return {
        "summary": key, "summary_text": text, "checks": checks,
        "face": {k: v.get(k) for k in ("decision", "reason", "score", "match_from", "review_from")},
        "id": facts,
        "text_front": front["lines"], "text_back": back["lines"] if back else None,
        "ms": {"id_front": front["ms"], "id_back": back["ms"] if back else None},
    }
