"""Saudi national ID / residence number rules.

Structural rules only: 10 digits, first digit 1 (citizen) or 2 (resident / Iqama), Luhn check digit.
A structurally valid number is NOT proof that it was issued or belongs to the holder.
"""

import datetime as dt

from . import CheckResult, failed, passed, warned
from .common import check_birth_and_age, check_expiry, check_name


def luhn_valid(number: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(number)):
        d = int(ch)
        if i % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


def normalize_number(value: str | None) -> str:
    # Accept Arabic-Indic digits as typed from the card.
    table = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")
    return "".join((value or "").translate(table).split()).replace("-", "")


def check_id_number(value: str | None) -> list[CheckResult]:
    number = normalize_number(value)
    if not (len(number) == 10 and number.isdigit()):
        return [failed("id_number_format", "retry", "Saudi ID number must be exactly 10 digits")]
    if number[0] not in "12":
        return [failed("id_number_format", "retry", "Saudi ID number must start with 1 (citizen) or 2 (resident)")]
    results = [passed("id_number_format")]
    if not luhn_valid(number):
        results.append(failed("id_number_checksum", "retry", "Check digit does not match: re-check the number"))
    else:
        results.append(passed("id_number_checksum"))
    if number[0] == "2":
        results.append(warned("holder_type", "Resident number (Iqama): confirm residents are in pilot scope"))
    else:
        results.append(passed("holder_type", holder="citizen"))
    return results


def check_saudi_id(fields: dict, today: dt.date, min_age: int) -> list[CheckResult]:
    results: list[CheckResult] = []
    results += check_id_number(fields.get("document_number"))
    results.append(check_name(fields))
    results += check_birth_and_age(fields, today, min_age)
    results.append(check_expiry(fields, today))
    return results
