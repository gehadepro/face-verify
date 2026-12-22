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


def swap(n, i):
    return n[:i] + {"6": "9", "9": "6"}[n[i]] + n[i + 1:]


def test_one_six_nine_swap_is_corrected():
    eg = finish("2960101010009", egypt)                        # invented; 9s at positions 1 and 12
    misread = swap(eg, 1)                                       # the reader saw ٦ instead of ٩
    r = analyse(["جمهورية مصر العربية", misread.translate(EA)])
    assert (r["status"], r["number"], r["corrected_from"]) == ("valid", eg, misread)
    ae_misread = swap(AE, 4)
    r = analyse(["United Arab Emirates", ae_misread])
    assert (r["status"], r["number"], r["corrected_from"]) == ("valid", AE, ae_misread)
    assert analyse(["جمهورية مصر العربية", eg])["corrected_from"] is None      # clean read: nothing corrected


def test_no_correction_without_check_digit_or_with_two_swaps():
    r = analyse(["الجمهورية التونسية", "06123456"])            # Tunisia: no check digit, so nothing to correct
    assert (r["status"], r["corrected_from"]) == ("format_only", None)
    eg = finish("2960101010009", egypt)
    two = swap(swap(eg, 1), 12)                                 # two misread digits: never guessed
    r = analyse(["جمهورية مصر العربية", two])
    assert (r["status"], r["number"], r["corrected_from"]) == ("invalid", two, None)


def test_two_misreads_are_never_fixed_wrongly():
    """Search invented Egyptian numbers for the trap: two 6/9 misread, and swapping a third (correct) 6/9 passes
    the check by chance. The old rule would show that wrong number as corrected; now no fix is made."""
    from app.checks.id_rules import EGY_GOV, one_swap_fix
    import random
    rnd, traps = random.Random(7), 0
    for _ in range(4000):
        body = f"2{rnd.randint(40, 99)}{rnd.randint(1, 12):02d}{rnd.randint(1, 28):02d}{rnd.choice(sorted(EGY_GOV))}{rnd.randint(0, 9999):04d}"
        eg = finish(body, egypt)
        pos = [i for i, c in enumerate(eg) if c in "69"]
        if len(pos) < 3:
            continue
        read = swap(swap(eg, pos[0]), pos[1])
        if egypt(read):
            continue
        chance = [swap(read, i) for i in pos[2:] if egypt(swap(read, i))]
        if not chance:
            continue
        traps += 1
        assert one_swap_fix([read], egypt) is None, (eg, read, chance)
    assert traps >= 3            # the trap really occurs, so the test means something


def test_corrected_number_never_decides_the_country_alone():
    r = analyse(["xx", swap(AE, 4)])                            # no country words, misread number
    assert r["country"] is None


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
