"""Text of an Arabic ID card -> country -> check of the ID number with that country's rules. Plain Python.

analyse(lines) returns {country, how, number, status, ...}
  status  "valid"        number has the right format and passes a check-digit or date rule
          "format_only"  format fits, but we know no stronger rule for this country
          "invalid"      a number was found but it breaks the rules
          "none"         no number found
Rule strength per country is in COUNTRIES[..]["tested"]; "no" means the rule was never tried on real cards.
read_card(lines) adds the data held in the number, the data printed on the card, and how the two compare.
Tests: tests/test_id_rules.py.
"""
import datetime
import difflib
import re
import unicodedata

_DIG = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
_DROP = re.compile("[\u200e\u200f\u202a-\u202e\u2066-\u2069\u0610-\u061A\u064B-\u065F\u0670\u06D6-\u06ED\u0640]")


def norm(s):
    s = _DROP.sub("", unicodedata.normalize("NFKC", str(s or ""))).translate(_DIG).upper()
    s = re.sub("[إأآٱ]", "ا", s).replace("ى", "ي").replace("ة", "ه")
    s = "".join(c for c in unicodedata.normalize("NFD", s) if not ("\u0300" <= c <= "\u036f"))      # É -> E
    return " ".join(re.sub(r"[^\w\s]", " ", s).split())


def _date(y, m, d):
    try:
        return datetime.date(y, m, d) <= datetime.date.today()
    except ValueError:
        return False


def luhn(n):
    t = 0
    for i, c in enumerate(reversed(n)):
        v = int(c) * (1 + i % 2)
        t += v - 9 if v > 9 else v
    return t % 10 == 0


EGY_GOV = {f"{g:02d}" for g in [*range(1, 5), *range(11, 20), *range(21, 30), *range(31, 36), 88]}


def egypt(n):
    if n[7:9] not in EGY_GOV or not _date((1900 if n[0] == "2" else 2000) + int(n[1:3]), int(n[3:5]), int(n[5:7])):
        return False
    c = 11 - sum(int(a) * w for a, w in zip(n, (2, 7, 6, 5, 4, 3, 2, 7, 6, 5, 4, 3, 2))) % 11
    return (c if c < 10 else c - 10) == int(n[13])


def uae(n):
    return 1900 <= int(n[3:7]) <= datetime.date.today().year and luhn(n)


def kuwait(n):
    if not _date((1900 if n[0] == "2" else 2000) + int(n[1:3]), int(n[3:5]), int(n[5:7])):
        return False
    return 11 - sum(int(a) * w for a, w in zip(n, (2, 1, 6, 3, 7, 9, 10, 5, 8, 4, 2))) % 11 == int(n[11])


# pat: number format; check: stronger rule or None; words: text printed on the card (normalised by norm())
COUNTRIES = {
    "EGY": dict(name="Egypt", pat=r"[23]\d{13}", check=egypt, tested="yes", words=["جمهورية مصر العربية", "بطاقة تحقيق الشخصية", "مصر العربية", "البطاقة سارية حتى"]),
    "ARE": dict(name="UAE", pat=r"784\d{12}", check=uae, tested="yes", words=["الإمارات العربية المتحدة", "UNITED ARAB EMIRATES", "الهيئة الاتحادية للهوية", "EMIRATES ID"]),
    "SAU": dict(name="Saudi Arabia", pat=r"[12]\d{9}", check=luhn, tested="no", words=["المملكة العربية السعودية", "KINGDOM OF SAUDI ARABIA", "بطاقة الهوية الوطنية السعودية"]),
    "PSE": dict(name="Palestine", pat=r"\d{9}", check=luhn, tested="yes", words=["السلطة الوطنية الفلسطينية", "السلطة الفلسطينية", "دولة فلسطين", "الفلسطينية", "PALESTINIAN AUTHORITY", "STATE OF PALESTINE", "الإدارة المدنية"]),
    "TUN": dict(name="Tunisia", pat=r"[01]\d{7}", check=None, tested="yes", words=["الجمهورية التونسية", "REPUBLIQUE TUNISIENNE", "التونسية"]),
    "MAR": dict(name="Morocco", pat=r"[A-Z]{1,2}\d{4,7}", check=None, tested="yes", words=["المملكة المغربية", "ROYAUME DU MAROC", "البطاقة الوطنية للتعريف", "CARTE NATIONALE D IDENTITE MAROC"]),
    "DZA": dict(name="Algeria", pat=r"\d{18}|\d{9}", check=None, tested="yes", words=["الجمهورية الجزائرية", "الجزائرية الديمقراطية الشعبية", "REPUBLIQUE ALGERIENNE", "ALGERIENNE DEMOCRATIQUE"]),
    "KWT": dict(name="Kuwait", pat=r"[23]\d{11}", check=kuwait, tested="no", words=["دولة الكويت", "STATE OF KUWAIT"]),
    "QAT": dict(name="Qatar", pat=r"[23]\d{10}", check=None, tested="no", words=["دولة قطر", "STATE OF QATAR"]),
    "BHR": dict(name="Bahrain", pat=r"\d{9}", check=None, tested="no", words=["مملكة البحرين", "KINGDOM OF BAHRAIN"]),
    "OMN": dict(name="Oman", pat=r"\d{7,9}", check=None, tested="no", words=["سلطنة عمان", "SULTANATE OF OMAN"]),
    "JOR": dict(name="Jordan", pat=r"\d{10}", check=None, tested="no", words=["المملكة الأردنية الهاشمية", "HASHEMITE KINGDOM OF JORDAN"]),
    "IRQ": dict(name="Iraq", pat=r"\d{12}", check=None, tested="no", words=["جمهورية العراق", "REPUBLIC OF IRAQ", "كوماري عيراق"]),
    "LBN": dict(name="Lebanon", pat=r"\d{12}", check=None, tested="no", words=["الجمهورية اللبنانية", "REPUBLIQUE LIBANAISE"]),
    "SYR": dict(name="Syria", pat=r"\d{11}", check=None, tested="no", words=["الجمهورية العربية السورية", "SYRIAN ARAB REPUBLIC"]),
    "YEM": dict(name="Yemen", pat=r"\d{11}", check=None, tested="no", words=["الجمهورية اليمنية", "REPUBLIC OF YEMEN"]),
    "LBY": dict(name="Libya", pat=r"[12]\d{11}", check=None, tested="no", words=["دولة ليبيا", "ليبيا", "STATE OF LIBYA"]),
    "SDN": dict(name="Sudan", pat=r"\d{11}", check=None, tested="no", words=["جمهورية السودان", "REPUBLIC OF SUDAN"]),
}
for _c in COUNTRIES.values():
    _c["key"] = [norm(w).replace(" ", "") for w in _c["words"]]


def _near(key, text):
    """best similarity of key to any stretch of text, 0..1 (tolerates a few misread letters)"""
    if key in text:
        return 1.0
    n = len(key)
    if n < 8 or len(text) < n - 2:
        return 0.0
    best, sm = 0.0, difflib.SequenceMatcher(None, autojunk=False)
    sm.set_seq2(key)
    for i in range(0, max(1, len(text) - n + 1)):
        sm.set_seq1(text[i:i + n])
        if sm.real_quick_ratio() > best and sm.quick_ratio() > best:
            best = max(best, sm.ratio())
    return best


def country_from_words(lines):
    text = [norm(x).replace(" ", "") for x in lines]
    text = [t for t in text if t] + ["".join(text)]
    score = {}
    for c, d in COUNTRIES.items():
        score[c] = max((_near(k, t) * (1 + min(len(k), 24) / 1000) for k in d["key"] for t in text), default=0)
    order = sorted(score, key=score.get, reverse=True)
    a, b = order[0], order[1]
    return (a, score[a]) if score[a] >= .80 and score[a] - score[b] >= .04 else (None, score[a])


def candidates(lines, pat):
    """strings in the lines that match the format; separators inside one number are ignored"""
    out = []
    for x in lines:
        t = norm(x)
        runs = [t.replace(" ", "")] + t.split()
        for r in runs:
            for m in re.finditer(rf"(?<![0-9])(?:{pat})(?![0-9])", r):
                if m.group() not in out:
                    out.append(m.group())
    return out


_SWAP = {"6": "9", "9": "6"}


def _flip(n, idx):
    return "".join(_SWAP[c] if i in idx else c for i, c in enumerate(n))


def one_swap_fix(cand, check):
    """The reader sometimes confuses the Arabic digits ٦ and ٩. If no number passes the check, try swapping a
    single 6/9 in each candidate. A fix is kept only if
      - exactly one corrected number passes, and
      - no PAIR of 6/9 swaps in that candidate passes too. If two digits were misread, swapping that pair gives
        the true number, which always passes; a single swap that passes as well is then a chance pass, i.e. a
        wrong number. Simulated on invented numbers, this takes wrong fixes from two misreads from about 11% to 0.
    Limits: a misread of another digit (not 6/9) can still be "fixed" wrongly (about 1 in 7 in simulation), and
    Egypt's check digit misses a 6/9 misread in the birth year's tens digit or the governorate code's first digit
    when the check digit is 1 (two remainders give 1), so such a number passes without any correction."""
    fixed = {}
    for n in cand:
        pos = [i for i, c in enumerate(n) if c in _SWAP]
        ones = [m for m in (_flip(n, {i}) for i in pos) if check(m)]
        if not ones:
            continue
        if any(check(_flip(n, {i, j})) for k, i in enumerate(pos) for j in pos[k + 1:]):
            return None                    # two misreads are possible: don't guess
        for m in ones:
            fixed.setdefault(m, n)
    return next(iter(fixed.items())) if len(fixed) == 1 else None


def number_for(lines, c):
    """(number, status, several, corrected_from); corrected_from is the misread number when one ٦/٩ was swapped"""
    d = COUNTRIES[c]
    cand = candidates(lines, d["pat"])
    good = [n for n in cand if d["check"] is None or d["check"](n)]
    if good:
        return good[0], ("valid" if d["check"] else "format_only"), len(set(good)) > 1, None
    if cand and d["check"]:
        fix = one_swap_fix(cand, d["check"])
        if fix:
            return fix[0], "valid", False, fix[1]
    return (cand[0], "invalid", False, None) if cand else ("", "none", False, None)


def analyse(lines):
    c, s = country_from_words(lines)
    how = "words"
    if c is None:
        # no readable country name: only formats that hardly occur by chance may decide (never a corrected one)
        for k in ("ARE", "EGY"):
            r = number_for(lines, k)
            if r[1] == "valid" and r[3] is None:
                c, how = k, "number"
                break
    if c is None:
        return dict(country=None, how="unknown", number="", status="none", several=False, corrected_from=None)
    n, st, several, fixed_from = number_for(lines, c)
    return dict(country=c, how=how, number=n, status=st, several=several, corrected_from=fixed_from)


# ---------- data held inside the number ----------
EGY_GOV_NAME = {"01": "Cairo", "02": "Alexandria", "03": "Port Said", "04": "Suez", "11": "Damietta", "12": "Dakahlia", "13": "Sharqia", "14": "Qalyubia",
                "15": "Kafr El Sheikh", "16": "Gharbia", "17": "Monufia", "18": "Beheira", "19": "Ismailia", "21": "Giza", "22": "Beni Suef", "23": "Fayoum",
                "24": "Minya", "25": "Asyut", "26": "Sohag", "27": "Qena", "28": "Aswan", "29": "Luxor", "31": "Red Sea", "32": "New Valley", "33": "Matrouh",
                "34": "North Sinai", "35": "South Sinai", "88": "Born abroad"}


def decode(n, c):
    """facts the number itself states; only for formats that carry them"""
    if c in ("EGY", "KWT"):
        out = {"birth_date": f"{'19' if n[0] == '2' else '20'}{n[1:3]}-{n[3:5]}-{n[5:7]}"}
        if c == "EGY":
            out.update(gender="M" if int(n[12]) % 2 else "F", governorate=EGY_GOV_NAME.get(n[7:9]))
        return out
    if c == "ARE":
        return {"birth_year": n[3:7]}
    if c == "SAU":
        return {"holder": "citizen" if n[0] == "1" else "resident"}
    if c == "QAT":
        return {"birth_year": ("19" if n[0] == "2" else "20") + n[1:3]}
    if c == "LBY":
        return {"gender": "M" if n[0] == "1" else "F", "birth_year": n[1:5]}
    return {}


# ---------- data printed on the card ----------
_MONTHS = {m: k for k, v in {1: "يناير جانفي كانون_الثاني JANVIER JANUARY JAN", 2: "فبراير فيفري شباط FEVRIER FEBRUARY FEB", 3: "مارس آذار MARS MARCH MAR", 4: "أبريل ابريل أفريل نيسان AVRIL APRIL APR",
           5: "مايو ماي أيار MAI MAY", 6: "يونيو يونيه جوان حزيران JUIN JUNE JUN", 7: "يوليو يوليوز يوليه جويلية تموز JUILLET JULY JUL", 8: "أغسطس غشت أوت آب AOUT AUGUST AUG",
           9: "سبتمبر شتنبر أيلول SEPTEMBRE SEPTEMBER SEP", 10: "أكتوبر تشرين_الأول OCTOBRE OCTOBER OCT", 11: "نوفمبر نونبر تشرين_الثاني NOVEMBRE NOVEMBER NOV",
           12: "ديسمبر دجنبر كانون_الأول DECEMBRE DECEMBER DEC"}.items() for m in (norm(x.replace("_", " ")) for x in v.split())}


def _iso(y, m, d):
    try:
        x = datetime.date(int(y), int(m), int(d))
    except ValueError:
        return None
    return x.isoformat() if 1900 <= x.year <= datetime.date.today().year + 25 else None


def dates_in(line):
    t = unicodedata.normalize("NFKC", _DROP.sub("", str(line or ""))).translate(_DIG)
    out = []
    for m in re.finditer(r"(?<!\d)((?:19|20)\d\d)\s*[/\-.\\|]\s*(\d{1,2})\s*[/\-.\\|]\s*(\d{1,2})(?!\d)", t):
        out.append(_iso(*m.groups()))
    for m in re.finditer(r"(?<!\d)(\d{1,2})\s*[/\-.\\|]\s*(\d{1,2})\s*[/\-.\\|]\s*((?:19|20)\d\d)(?!\d)", t):
        out.append(_iso(m[3], m[2], m[1]))
    n = norm(line)
    for m in re.finditer(r"(?<!\d)(\d{1,2}) ([^\W\d_]+(?: [^\W\d_]+)?) ((?:19|20)\d\d)(?!\d)", n):
        k = _MONTHS.get(m[2]) or _MONTHS.get(m[2].split()[0])
        if k:
            out.append(_iso(m[3], k, m[1]))
    if not out:       # "/" dropped, or read as the digit 1 (a known PaddleOCR habit)
        for m in re.finditer(r"(?<!\d)((?:19|20)\d\d)1?(0[1-9]|1[0-2])1?([0-2]\d|3[01])(?!\d)", t):
            out.append(_iso(*m.groups()))
    return [x for x in out if x]


def _labels(*w):
    return [norm(x).replace(" ", "") for x in w]


L_BIRTH = _labels("تاريخ الميلاد", "تاريخ الولادة", "المولود", "مولود", "مولودة", "الازدياد", "مزداد", "DATE OF BIRTH", "BIRTH", "NE LE", "NEE LE", "DATE DE NAISSANCE")
L_EXPIRY = _labels("تاريخ الانتهاء", "الانتهاء", "انتهاء", "صالحة", "سارية", "الصلاحية", "EXPIRY", "EXPIRATION", "VALABLE")
L_NAME = _labels("الاسم", "الإسم", "الاسم الشخصي", "الاسم الكامل", "NAME", "NOM")


def _dated(lines, labels, prefer):
    for i, x in enumerate(lines):
        k = norm(x).replace(" ", "")
        if any(w in k for w in labels):
            for y in lines[i:i + 3] + lines[max(0, i - 1):i]:
                d = dates_in(y)
                if d:
                    return prefer(d)
    return None


def printed(lines):
    today = datetime.date.today()
    every = [d for x in lines for d in dates_in(x)]
    out = {"birth_date": _dated(lines, L_BIRTH, min), "expiry_date": _dated(lines, L_EXPIRY, max), "gender": None, "name": None}
    if not out["birth_date"] and every and min(every) < today.replace(year=today.year - 14, day=1).isoformat():
        out["birth_date"] = min(every)
    if not out["expiry_date"] and len(set(every)) >= 2 and max(every) > today.replace(year=today.year - 12, day=1).isoformat():
        out["expiry_date"] = max(every)
    seen = set()
    for x in lines:
        w = norm(x).split()
        if {"ذكر", "MALE"} & set(w): seen.add("M")
        if {"انثي", "انثى", "FEMALE"} & set(w): seen.add("F")
        m = re.search(r"\b(?:SEX|SEXE|GENDER)\W*([MF])\b", " ".join(w))
        if m: seen.add(m[1])
    if len(seen) == 1:
        out["gender"] = seen.pop()
    for i, x in enumerate(lines):
        w = norm(x)
        for k in ("الاسم الكامل", "الاسم الشخصي", "الاسم", "NAME", "NOM"):
            k = norm(k)
            if w == k or w.startswith(k + " "):
                rest = w[len(k):].strip()
                nxt = norm(lines[i + 1]) if i + 1 < len(lines) else ""
                v = rest or nxt
                if len(v) >= 3 and not re.search(r"\d", v):
                    out["name"] = out["name"] or v
    return out


def compare(dec, prt):
    """match / mismatch / not_readable for each fact that the number states; no decision is taken"""
    out = {}
    if "birth_date" in dec:
        out["birth_date"] = "not_readable" if not prt["birth_date"] else "match" if prt["birth_date"] == dec["birth_date"] else "mismatch"
    if "birth_year" in dec:
        out["birth_year"] = "not_readable" if not prt["birth_date"] else "match" if prt["birth_date"][:4] == dec["birth_year"] else "mismatch"
    if "gender" in dec:
        out["gender"] = "not_readable" if not prt["gender"] else "match" if prt["gender"] == dec["gender"] else "mismatch"
    return out


def read_card(lines):
    """the whole text step: country, number, number check, data in the number, printed data, comparison"""
    a = analyse(lines)
    a["printed"] = printed(lines)
    a["decoded"] = decode(a["number"], a["country"]) if a["status"] in ("valid", "format_only") else {}
    a["compare"] = compare(a["decoded"], a["printed"])
    return a
