import datetime as dt

from app.checks.saudi_id import check_id_number, check_saudi_id, luhn_valid

TODAY = dt.date(2026, 12, 15)


def by_name(results):
    return {r.name: r for r in results}


def test_luhn():
    assert luhn_valid("1000000008")
    assert luhn_valid("2000000006")
    assert not luhn_valid("1000000009")


def test_valid_citizen_number():
    r = by_name(check_id_number("1000000008"))
    assert r["id_number_format"].status == "pass"
    assert r["id_number_checksum"].status == "pass"
    assert r["holder_type"].status == "pass"


def test_arabic_digits_and_spaces_accepted():
    r = by_name(check_id_number("١٠٠٠ ٠٠٠ ٠٠٨"))
    assert r["id_number_checksum"].status == "pass"


def test_resident_number_warns():
    assert by_name(check_id_number("2000000006"))["holder_type"].status == "warn"


def test_bad_checksum_is_retry():
    r = by_name(check_id_number("1000000009"))["id_number_checksum"]
    assert (r.status, r.severity) == ("fail", "retry")


def test_bad_format():
    for bad in ["12345", "3000000004", "10000000AB", None]:
        r = by_name(check_id_number(bad))["id_number_format"]
        assert r.status == "fail"


def fields(**over):
    base = {"document_number": "1000000008", "full_name": "Test Person",
            "date_of_birth": "1995-03-01", "expiry_date": "2030-01-01"}
    base.update(over)
    return base


def test_full_valid():
    assert all(r.status in ("pass", "warn") for r in check_saudi_id(fields(), TODAY, 18))


def test_under_18_rejected():
    r = by_name(check_saudi_id(fields(date_of_birth="2010-01-01"), TODAY, 18))["minimum_age"]
    assert (r.status, r.severity) == ("fail", "reject")


def test_expired_rejected():
    r = by_name(check_saudi_id(fields(expiry_date="2020-01-01"), TODAY, 18))["document_not_expired"]
    assert (r.status, r.severity) == ("fail", "reject")


def test_hijri_dates():
    # 1415-01-01 AH is in 1994; 1460-01-01 AH is in 2038
    res = by_name(check_saudi_id(
        fields(date_of_birth="1415-01-01", dob_calendar="hijri", expiry_date="1460-01-01", expiry_calendar="hijri"),
        TODAY, 18))
    assert res["date_of_birth_valid"].status == "pass"
    assert res["date_of_birth_valid"].details["gregorian"].startswith("1994")
    assert res["document_not_expired"].status == "pass"
