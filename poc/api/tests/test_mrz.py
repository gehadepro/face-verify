import datetime as dt

from app.checks.mrz import check_digit, check_passport, parse_td3

# ICAO Doc 9303 specimen passport
L1 = "P<UTOERIKSSON<<ANNA<MARIA<<<<<<<<<<<<<<<<<<<"
L2 = "L898902C36UTO7408122F1204159ZE184226B<<<<<10"


def by_name(results):
    return {r.name: r for r in results}


def test_check_digit():
    assert check_digit("L898902C3") == 6
    assert check_digit("740812") == 2
    assert check_digit("120415") == 9


def test_parse_specimen():
    td3, results = parse_td3(L1, L2, dt.date(2010, 1, 1))
    r = by_name(results)
    assert r["mrz_format"].status == "pass"
    assert r["mrz_check_digits"].status == "pass"
    assert td3.surname == "ERIKSSON"
    assert td3.given_names == "ANNA MARIA"
    assert td3.document_number == "L898902C3"
    assert td3.birth_date == dt.date(1974, 8, 12)
    assert td3.expiry_date == dt.date(2012, 4, 15)


def test_tampered_digit_detected():
    bad = L2[:13] + "750812" + L2[19:]  # change birth year, keep old check digit
    _, results = parse_td3(L1, bad, dt.date(2010, 1, 1))
    r = by_name(results)["mrz_check_digits"]
    assert r.status == "fail" and "birth_date" in r.details["fields"]


def test_wrong_length():
    _, results = parse_td3(L1, L2[:-1], dt.date(2010, 1, 1))
    assert by_name(results)["mrz_format"].status == "fail"


def test_passport_expired_and_cross_check():
    fields = {"mrz_line1": L1, "mrz_line2": L2, "full_name": "Anna Maria Eriksson",
              "document_number": "L898902C3", "date_of_birth": "1974-08-12", "nationality": "UTO"}
    r = by_name(check_passport(fields, dt.date(2026, 12, 15), 18))
    assert r["document_not_expired"].severity == "reject"
    assert r["mrz_matches_visual_zone"].status == "pass"

    fields["document_number"] = "X1234567"
    r = by_name(check_passport(fields, dt.date(2010, 1, 1), 18))
    assert r["mrz_matches_visual_zone"].status == "fail"
    assert r["mrz_matches_visual_zone"].severity == "review"
