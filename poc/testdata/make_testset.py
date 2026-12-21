r"""Turn a few face photos into a labelled test set for the verification POC.

Input:  testdata/faces/<person_name>/<photo>.jpg
        Ideally 2+ photos per person (e.g. one phone photo for the "ID", one webcam selfie).
        With only 1 photo, the selfie is made by altering that photo (scores will be optimistic).
        Use only photos of people who agreed to it, or public-domain photos.

Output: testdata/generated/<case_id>/{doc_front.jpg, selfie.jpg} and testdata/generated/manifest.json

The cards are clearly marked SPECIMEN / TEST and use a generic layout. They do not copy any real
ID design, and must not be used as identity documents.

Usage:  ..\api\.venv\Scripts\python.exe make_testset.py [--faces faces] [--out generated] [--seed 7]
"""

import argparse
import datetime as dt
import json
import random
import shutil
import sys
from pathlib import Path

import cv2
import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "api"))
from app.checks.face import FaceEngine  # noqa: E402

TODAY = dt.date.today()
FIRST = ["Test", "Sample", "Demo", "Trial", "Pilot"]
LAST = ["Person", "Subject", "Holder", "User", "Case"]


# ---------------------------------------------------------------- ID numbers


def luhn_digit(body: str) -> str:
    for d in "0123456789":
        n, total = body + d, 0
        for i, ch in enumerate(reversed(n)):
            v = int(ch)
            if i % 2 == 1:
                v = v * 2 - 9 if v * 2 > 9 else v * 2
            total += v
        if total % 10 == 0:
            return d
    raise AssertionError


def new_id(rng: random.Random) -> str:
    body = "1" + "".join(rng.choice("0123456789") for _ in range(8))
    return body + luhn_digit(body)


def bad_checksum(number: str) -> str:
    return number[:-1] + str((int(number[-1]) + 1) % 10)


# ---------------------------------------------------------------- images


def face_crop(engine: FaceEngine, img: np.ndarray, expand: float = 1.9) -> np.ndarray:
    """Head-and-shoulders crop around the largest face, 3:4 portrait."""
    used, faces = engine.detect(img)
    if len(faces) == 0:
        raise ValueError("no face found")
    x, y, w, h = faces[0][:4]
    cx, cy = x + w / 2, y + h / 2
    ch = h * expand * 1.2
    cw = ch * 0.75
    x1, y1 = int(max(0, cx - cw / 2)), int(max(0, cy - ch / 2))
    x2, y2 = int(min(used.shape[1], cx + cw / 2)), int(min(used.shape[0], cy + ch / 2))
    return used[y1:y2, x1:x2]


def render_card(portrait: np.ndarray, f: dict, rng: random.Random) -> np.ndarray:
    W, H = 1200, 756  # ID-1 aspect ratio
    card = np.zeros((H, W, 3), np.uint8)
    for yy in range(H):  # soft gradient
        card[yy, :] = (235 - yy // 12, 228 - yy // 20, 214 - yy // 30)
    cv2.rectangle(card, (0, 0), (W, 110), (90, 120, 60), -1)
    cv2.putText(card, "SPECIMEN - TEST DOCUMENT - NOT VALID", (40, 70), cv2.FONT_HERSHEY_DUPLEX, 1.25, (255, 255, 255), 2)

    ph, pw = 420, 315
    p = cv2.resize(portrait, (pw, ph), interpolation=cv2.INTER_CUBIC)
    card[170:170 + ph, 60:60 + pw] = p
    cv2.rectangle(card, (60, 170), (60 + pw, 170 + ph), (60, 60, 60), 2)

    lines = [("Name", f["full_name"]), ("ID No", f["document_number"]),
             ("Date of birth", f["date_of_birth"]), ("Expiry", f["expiry_date"]), ("Sex", f["sex"])]
    for i, (k, v) in enumerate(lines):
        y = 210 + i * 80
        cv2.putText(card, k, (430, y), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (90, 90, 90), 2)
        cv2.putText(card, v, (430, y + 38), cv2.FONT_HERSHEY_DUPLEX, 1.1, (20, 20, 20), 2)

    overlay = card.copy()  # diagonal watermark
    cv2.putText(overlay, "TEST", (380, 560), cv2.FONT_HERSHEY_DUPLEX, 7, (120, 120, 200), 18)
    card = cv2.addWeighted(overlay, 0.25, card, 0.75, 0)

    # Place on a table-like background with a slight perspective, like a phone photo
    bg = np.full((1000, 1450, 3), (70 + rng.randint(0, 30), 80, 90), np.uint8)
    src = np.float32([[0, 0], [W, 0], [W, H], [0, H]])
    j = lambda: rng.uniform(-25, 25)  # noqa: E731
    dst = np.float32([[120 + j(), 110 + j()], [1330 + j(), 120 + j()], [1320 + j(), 880 + j()], [130 + j(), 870 + j()]])
    m = cv2.getPerspectiveTransform(src, dst)
    warped = cv2.warpPerspective(card, m, (bg.shape[1], bg.shape[0]))
    mask = cv2.warpPerspective(np.full((H, W), 255, np.uint8), m, (bg.shape[1], bg.shape[0]))
    bg[mask > 0] = warped[mask > 0]
    noise = np.random.default_rng(rng.randint(0, 10**6)).normal(0, 4, bg.shape)
    return np.clip(bg.astype(np.float32) + noise, 0, 255).astype(np.uint8)


def make_selfie(img: np.ndarray, rng: random.Random, altered: bool) -> np.ndarray:
    out = img.copy()
    if altered:  # only one photo available: make it look like a different capture
        h, w = out.shape[:2]
        m = cv2.getRotationMatrix2D((w / 2, h / 2), rng.uniform(-6, 6), rng.uniform(1.0, 1.1))
        out = cv2.warpAffine(out, m, (w, h), borderMode=cv2.BORDER_REFLECT)
        out = cv2.convertScaleAbs(out, alpha=rng.uniform(0.85, 1.15), beta=rng.uniform(-15, 15))
        if rng.random() < 0.5:
            out = cv2.flip(out, 1)
    short = min(out.shape[:2])
    if short < 720:
        s = 720 / short
        out = cv2.resize(out, None, fx=s, fy=s, interpolation=cv2.INTER_CUBIC)
    return out


def blur(img):
    return cv2.GaussianBlur(img, (0, 0), 6)


def darken(img):
    return cv2.convertScaleAbs(img, alpha=0.2, beta=0)


def glare(img):
    out = img.copy()
    h, w = out.shape[:2]
    cv2.ellipse(out, (int(w * 0.55), int(h * 0.45)), (int(w * 0.28), int(h * 0.22)), 20, 0, 360, (255, 255, 255), -1)
    return out


def screen_replay(img):
    """Rough simulation of re-photographing a screen: moire lines, colour cast, softness. Not a real attack."""
    out = img.astype(np.float32)
    h, w = out.shape[:2]
    yy, xx = np.mgrid[0:h, 0:w]
    out *= (0.85 + 0.15 * np.sin((xx * 0.9 + yy * 0.35)))[..., None]
    out[..., 0] *= 1.12
    out = cv2.GaussianBlur(np.clip(out, 0, 255).astype(np.uint8), (0, 0), 1.2)
    return out


# ---------------------------------------------------------------- cases


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--faces", default=str(HERE / "faces"))
    ap.add_argument("--out", default=str(HERE / "generated"))
    ap.add_argument("--seed", type=int, default=7)
    args = ap.parse_args()
    rng = random.Random(args.seed)

    engine = FaceEngine(str(HERE.parent / "api" / "models"), "face_detection_yunet_2023mar.onnx",
                        "face_recognition_sface_2021dec.onnx")
    if not engine.available:
        raise SystemExit("Face models missing: run api/scripts/download_models.py first")

    people = {}
    for d in sorted(Path(args.faces).iterdir()) if Path(args.faces).is_dir() else []:
        photos = [cv2.imread(str(p)) for p in sorted(d.iterdir()) if p.suffix.lower() in (".jpg", ".jpeg", ".png")]
        photos = [p for p in photos if p is not None]
        if photos:
            people[d.name] = photos
    if not people:
        raise SystemExit(f"No photos found. Put them in {args.faces}/<person>/photo.jpg")

    out = Path(args.out)
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    manifest = []

    def fields(number, dob=None, expiry=None):
        return {"full_name": f"{rng.choice(FIRST)} {rng.choice(LAST)}", "document_number": number,
                "date_of_birth": dob or f"{rng.randint(1975, 2003)}-{rng.randint(1, 12):02d}-{rng.randint(1, 28):02d}",
                "expiry_date": expiry or f"{TODAY.year + rng.randint(1, 8)}-{rng.randint(1, 12):02d}-15",
                "sex": rng.choice("MF"), "dob_calendar": "gregorian", "expiry_calendar": "gregorian"}

    def add(case_id, person, label, card_img, selfie_img, f, expect, expect_checks=None, note=""):
        d = out / case_id
        d.mkdir()
        cv2.imwrite(str(d / "doc_front.jpg"), card_img, [cv2.IMWRITE_JPEG_QUALITY, 92])
        cv2.imwrite(str(d / "selfie.jpg"), selfie_img, [cv2.IMWRITE_JPEG_QUALITY, 92])
        manifest.append({"case_id": case_id, "person": person, "test_label": label, "fields": f,
                         "expected_decision": expect, "expected_checks": expect_checks or {}, "note": note})

    names = list(people)
    for pi, name in enumerate(names):
        photos = people[name]
        try:
            portrait = face_crop(engine, photos[0])
        except ValueError:
            print(f"skip {name}: no face found in first photo")
            continue
        altered = len(photos) < 2
        selfie = make_selfie(photos[1] if not altered else photos[0], rng, altered)
        number = new_id(rng)
        card = lambda f: render_card(portrait, f, rng)  # noqa: E731
        p = f"{pi:02d}_{name}"
        sel_note = "selfie made by altering the ID photo" if altered else ""

        f = fields(number)
        add(f"{p}_genuine", name, "genuine", card(f), selfie, f, "manual_review", note=sel_note)
        f2 = dict(f)
        add(f"{p}_duplicate", name, "genuine", card(f2), selfie, f2, "manual_review",
            {"duplicate_document": "fail"}, "same ID number as the genuine case")
        f = fields(new_id(rng))
        add(f"{p}_blurry_card", name, "genuine", blur(card(f)), selfie, f, "retry", {"quality_doc_front_sharpness": "fail"})
        f = fields(new_id(rng))
        add(f"{p}_dark_selfie", name, "genuine", card(f), darken(selfie), f, "retry", {"quality_selfie_exposure": "fail"})
        f = fields(new_id(rng))
        add(f"{p}_glare_card", name, "genuine", glare(card(f)), selfie, f, "retry", {"quality_doc_front_glare": "fail"})
        f = fields(new_id(rng), expiry=f"{TODAY.year - 2}-06-15")
        add(f"{p}_expired", name, "genuine", card(f), selfie, f, "reject", {"document_not_expired": "fail"})
        f = fields(new_id(rng), dob=f"{TODAY.year - 15}-06-15")
        add(f"{p}_under18", name, "genuine", card(f), selfie, f, "reject", {"minimum_age": "fail"})
        f = fields(new_id(rng))
        typed = dict(f, document_number=bad_checksum(f["document_number"]))
        add(f"{p}_typo_id", name, "genuine", card(f), selfie, typed, "retry", {"id_number_checksum": "fail"},
            "ID number mistyped (last digit)")

        # Attacks: the "selfie" is a photo of the ID photo, or a simulated screen replay
        f = fields(new_id(rng))
        c = card(f)
        attack = make_selfie(cv2.resize(portrait, (540, 720)), rng, True)
        add(f"{p}_attack_print", name, "attack_print", c, attack, f, "manual_review",
            note="selfie is the ID portrait itself")
        f = fields(new_id(rng))
        add(f"{p}_attack_screen", name, "attack_screen", card(f), screen_replay(selfie), f, "manual_review",
            note="simulated screen replay, not a real attack")

        # Impostors: this person's ID with every other person's selfie
        for qi, other in enumerate(names):
            if other == name:
                continue
            f = fields(new_id(rng))
            other_selfie = make_selfie(people[other][-1], rng, len(people[other]) < 2)
            add(f"{p}_impostor_{qi:02d}_{other}", name, "impostor", card(f), other_selfie, f, "manual_review")

    (out / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    labels = {}
    for m in manifest:
        labels[m["test_label"]] = labels.get(m["test_label"], 0) + 1
    print(f"{len(manifest)} cases from {len(people)} people -> {out}")
    print("by label:", labels)


if __name__ == "__main__":
    main()
