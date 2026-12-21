"""Checks shared by all document types: name, date of birth / age, expiry."""

import datetime as dt

from . import CheckResult, failed, passed, warned
from .dates import age_on, parse_date


def check_name(fields: dict) -> CheckResult:
    name = (fields.get("full_name") or "").strip()
    if len(name) < 2:
        return failed("full_name_present", "retry", "Full name is missing")
    return passed("full_name_present")


def check_birth_and_age(fields: dict, today: dt.date, min_age: int) -> list[CheckResult]:
    try:
        dob = parse_date(fields.get("date_of_birth"), fields.get("dob_calendar", "gregorian"))
    except ValueError as exc:
        return [failed("date_of_birth_valid", "retry", f"Date of birth unreadable: {exc}")]
    if dob > today:
        return [failed("date_of_birth_valid", "retry", "Date of birth is in the future")]
    if dob.year < 1900:
        return [failed("date_of_birth_valid", "retry", "Date of birth is implausible")]
    results = [passed("date_of_birth_valid", gregorian=dob.isoformat())]
    age = age_on(dob, today)
    if age < min_age:
        results.append(failed("minimum_age", "reject", f"Holder is under {min_age}"))
    else:
        results.append(passed("minimum_age", age_band=_age_band(age)))
    return results


def check_expiry(fields: dict, today: dt.date) -> CheckResult:
    try:
        exp = parse_date(fields.get("expiry_date"), fields.get("expiry_calendar", "gregorian"))
    except ValueError as exc:
        return failed("document_not_expired", "retry", f"Expiry date unreadable: {exc}")
    if exp < today:
        return failed("document_not_expired", "reject", "Document is expired", gregorian=exp.isoformat())
    if (exp - today).days > 365 * 15:
        return warned("document_not_expired", "Expiry date is unusually far in the future", gregorian=exp.isoformat())
    return passed("document_not_expired", gregorian=exp.isoformat())


def _age_band(age: int) -> str:
    lo = (age // 5) * 5
    return f"{lo}-{lo + 4}"
