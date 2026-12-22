"""Country and ID-number rules, with invented numbers only."""
from app.checks.id_rules import COUNTRIES, analyse, country_from_words, dates_in, egypt, luhn, read_card

EA = str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩")


def finish(body, ok):
    """complete an invented number with the last digit that passes the rule"""
    return next(body + str(k) for k in range(10) if ok(body + str(k)))


EG = finish("2900101010001", egypt)
AE = finish("78419900000001", luhn)
SA = finish("100000001", luhn)


def test_analyse_cases():
    cases = [
        (["بطاقة تحقيق الشخصية", "جمهورية مصر العربية", EG.translate(EA)], "EGY", "valid"),
        (["جمهوريه مضر العربيه", " ".join(EG)], "EGY", "valid"),                       # misread letter, spaced digits
        (["جمهورية مصر العربية", EG[:-1] + str((int(EG[-1]) + 1) % 10)], "EGY", "invalid"),
        (["United Arab Emirates", f"{AE[:3]}-{AE[3:7]}-{AE[7:14]}-{AE[14]}"], "ARE", "valid"),
        (["xx", AE], "ARE", "valid"),
        (["المملكة العربية السعودية", SA], "SAU", "valid"),
        (["المملكة المغربية", "ROYAUME DU MAROC", "AB123456"], "MAR", "format_only"),
        (["المملكة الأردنية الهاشمية", "9991000000"], "JOR", "format_only"),
        (["الجمهورية التونسية", "بطاقة التعريف الوطنية", "01234567"], "TUN", "format_only"),
        (["RÉPUBLIQUE ALGÉRIENNE DÉMOCRATIQUE ET POPULAIRE", "1" * 18], "DZA", "format_only"),
        (["الجمهورية العربية السورية", "0" * 11], "SYR", "format_only"),
        (["hello", "123"], None, "none"),
        ([], None, "none"),
    ]
    for lines, country, status in cases:
        r = analyse(lines)
        assert (r["country"], r["status"]) == (country, status), lines


def test_every_country_recognises_its_own_words():
    for c, d in COUNTRIES.items():
        for w in d["words"]:
            assert country_from_words([w])[0] == c, w


def test_dates():
    assert dates_in("١٩٩٠/٠١/٠٢") == ["1990-01-02"] and dates_in("02.01.1990") == ["1990-01-02"]
    assert dates_in("12 جانفي 1990") == ["1990-01-12"] and dates_in("12 AOÛT 1990") == ["1990-08-12"]
    assert dates_in("١٩٩٠١٠٣٠٢") == ["1990-03-02"] and dates_in("19900302") == ["1990-03-02"]
    assert dates_in("2026/13/40") == []


def test_read_card_compares_number_with_card():
    r = read_card(["جمهورية مصر العربية", EG, "ذكر", "تاريخ الميلاد", "1990/01/01"])
    assert r["decoded"]["birth_date"] == "1990-01-01"
    assert r["compare"] == {"birth_date": "match", "gender": "match" if int(EG[12]) % 2 else "mismatch"}
    r = read_card(["United Arab Emirates", AE, "Name: TEST PERSON", "Date of Birth 05/05/1985", "Expiry Date 01/02/2030", "Sex: F"])
    assert r["compare"] == {"birth_year": "mismatch"}
    assert r["printed"]["expiry_date"] == "2030-02-01" and r["printed"]["gender"] == "F" and r["printed"]["name"] == "TEST PERSON"
    assert read_card(["جمهورية مصر العربية", EG])["compare"] == {"birth_date": "not_readable", "gender": "not_readable"}
