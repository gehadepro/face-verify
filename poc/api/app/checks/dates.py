import datetime as dt

from hijridate import Hijri


def parse_date(value: str | None, calendar: str = "gregorian") -> dt.date:
    """Parse YYYY-MM-DD in the Gregorian or Hijri (Umm al-Qura) calendar. Raises ValueError."""
    if not value or not str(value).strip():
        raise ValueError("missing")
    parts = str(value).strip().replace("/", "-").split("-")
    if len(parts) != 3 or not all(p.isdigit() for p in parts):
        raise ValueError(f"expected YYYY-MM-DD, got {value!r}")
    y, m, d = (int(p) for p in parts)
    if calendar == "hijri":
        try:
            g = Hijri(y, m, d).to_gregorian()
        except (ValueError, OverflowError) as exc:
            raise ValueError(f"invalid Hijri date {value!r}: {exc}") from exc
        return dt.date(g.year, g.month, g.day)
    return dt.date(y, m, d)


def age_on(birth: dt.date, today: dt.date) -> int:
    return today.year - birth.year - ((today.month, today.day) < (birth.month, birth.day))
