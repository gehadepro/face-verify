"""Passport MRZ (ICAO Doc 9303, TD3: 2 lines x 44 characters) parsing and check digits.

Valid check digits show the MRZ was transcribed consistently. They do NOT prove the passport is genuine.
"""

import datetime as dt
import re
from dataclasses import dataclass

from . import CheckResult, failed, passed
from .common import check_birth_and_age, check_expiry, check_name
from .dates import parse_date

_CHARSET = re.compile(r"^[A-Z0-9<]{44}$")
_WEIGHTS = (7, 3, 1)


def _char_value(c: str) -> int:
    if c.isdigit():
        return int(c)
    if c == "<":
        return 0
    return ord(c) - ord("A") + 10


def check_digit(data: str) -> int:
    return sum(_char_value(c) * _WEIGHTS[i % 3] for i, c in enumerate(data)) % 10


def _digit_ok(data: str, digit: str) -> bool:
    if digit == "<":
        # Allowed only for an empty optional-data field
        return set(data) <= {"<"}
    return digit.isdigit() and check_digit(data) == int(digit)


def _yymmdd(s: str, today: dt.date, kind: str) -> dt.date | None:
    if not s.isdigit():
        return None
    yy, mm, dd = int(s[:2]), int(s[2:4]), int(s[4:6])
    if kind == "birth":
        year = 2000 + yy if 2000 + yy <= today.year else 1900 + yy
    else:
        year = 2000 + yy
    try:
        return dt.date(year, mm, dd)
    except ValueError:
        return None


@dataclass
class TD3:
    document_code: str
    issuing_state: str
    surname: str
    given_names: str
    document_number: str
    nationality: str
    birth_date: dt.date | None
    sex: str
    expiry_date: dt.date | None


def normalize_line(line: str | None) -> str:
    return (line or "").strip().upper().replace(" ", "")


def parse_td3(line1: str, line2: str, today: dt.date) -> tuple[TD3 | None, list[CheckResult]]:
    l1, l2 = normalize_line(line1), normalize_line(line2)
    if not (_CHARSET.match(l1) and _CHARSET.match(l2)):
        return None, [failed("mrz_format", "retry", "MRZ must be 2 lines of 44 characters (A-Z, 0-9, <)")]
    if l1[0] != "P":
        return None, [failed("mrz_format", "retry", "Line 1 must start with 'P' for a passport")]

    results = [passed("mrz_format")]
    names = l1[5:].split("<<", 1)
    td3 = TD3(
        document_code=l1[0:2].replace("<", ""),
        issuing_state=l1[2:5].replace("<", ""),
        surname=names[0].replace("<", " ").strip(),
        given_names=(names[1] if len(names) > 1 else "").replace("<", " ").strip(),
        document_number=l2[0:9].replace("<", ""),
        nationality=l2[10:13].replace("<", ""),
        birth_date=_yymmdd(l2[13:19], today, "birth"),
        sex=l2[20],
        expiry_date=_yymmdd(l2[21:27], today, "expiry"),
    )

    digit_checks = {
        "document_number": (l2[0:9], l2[9]),
        "birth_date": (l2[13:19], l2[19]),
        "expiry_date": (l2[21:27], l2[27]),
        "optional_data": (l2[28:42], l2[42]),
        "composite": (l2[0:10] + l2[13:20] + l2[21:43], l2[43]),
    }
    bad = [name for name, (data, digit) in digit_checks.items() if not _digit_ok(data, digit)]
    if bad:
        results.append(failed("mrz_check_digits", "retry", "MRZ check digit mismatch: " + ", ".join(bad), fields=bad))
    else:
        results.append(passed("mrz_check_digits"))

    if td3.birth_date is None or td3.expiry_date is None:
        results.append(failed("mrz_dates", "retry", "MRZ birth or expiry date is not a real date"))
    if td3.sex not in "MF<":
        results.append(failed("mrz_sex", "retry", "MRZ sex must be M, F or <"))
    return td3, results


def check_passport(fields: dict, today: dt.date, min_age: int) -> list[CheckResult]:
    td3, results = parse_td3(fields.get("mrz_line1", ""), fields.get("mrz_line2", ""), today)
    results.append(check_name(fields))
    if td3 is None:
        # Without a parsable MRZ, fall back to the typed fields for age/expiry.
        results += check_birth_and_age(fields, today, min_age)
        results.append(check_expiry(fields, today))
        return results

    # Age and expiry come from the MRZ.
    if td3.birth_date:
        results += check_birth_and_age(
            {"date_of_birth": td3.birth_date.isoformat(), "dob_calendar": "gregorian"}, today, min_age
        )
    if td3.expiry_date:
        if td3.expiry_date < today:
            results.append(failed("document_not_expired", "reject", "Passport is expired"))
        else:
            results.append(passed("document_not_expired", gregorian=td3.expiry_date.isoformat()))

    results.append(_cross_check(fields, td3))
    return results


def _cross_check(fields: dict, td3: TD3) -> CheckResult:
    """Typed/extracted visual-zone fields must agree with the MRZ."""
    mismatches = []
    number = "".join((fields.get("document_number") or "").upper().split())
    if number and number != td3.document_number:
        mismatches.append("document_number")
    nat = (fields.get("nationality") or "").strip().upper()
    if nat and len(nat) == 3 and nat != td3.nationality:
        mismatches.append("nationality")
    for key, mrz_date in (("date_of_birth", td3.birth_date), ("expiry_date", td3.expiry_date)):
        raw = fields.get(key)
        if raw and mrz_date:
            try:
                if parse_date(raw, fields.get("dob_calendar" if key == "date_of_birth" else "expiry_calendar", "gregorian")) != mrz_date:
                    mismatches.append(key)
            except ValueError:
                mismatches.append(key)
    if mismatches:
        return failed("mrz_matches_visual_zone", "review", "Fields differ from MRZ: " + ", ".join(mismatches), fields=mismatches)
    return passed("mrz_matches_visual_zone")
