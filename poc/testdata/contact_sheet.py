r"""Make one overview image of a generated test set: ID card + selfie per case, with label and expected result.

Usage:  ..\api\.venv\Scripts\python.exe contact_sheet.py [--set generated]
Writes <set>/contact_sheet.jpg (and adds actual results if <set>/results.csv exists).
"""

import argparse
import csv
import json
from pathlib import Path

import cv2
import numpy as np

HERE = Path(__file__).resolve().parent
TILE_W, IMG_H, TEXT_H = 620, 260, 70
COLS = 3


def fit(img, w, h):
    s = min(w / img.shape[1], h / img.shape[0])
    r = cv2.resize(img, (int(img.shape[1] * s), int(img.shape[0] * s)), interpolation=cv2.INTER_AREA)
    out = np.full((h, w, 3), 245, np.uint8)
    y, x = (h - r.shape[0]) // 2, (w - r.shape[1]) // 2
    out[y:y + r.shape[0], x:x + r.shape[1]] = r
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--set", default=str(HERE / "generated"))
    args = ap.parse_args()
    base = Path(args.set)
    cases = json.loads((base / "manifest.json").read_text(encoding="utf-8"))
    results = {}
    if (base / "results.csv").is_file():
        with open(base / "results.csv", encoding="utf-8") as fh:
            results = {r["case_id"]: r for r in csv.DictReader(fh)}

    tiles = []
    for c in cases:
        d = base / c["case_id"]
        card = fit(cv2.imread(str(d / "doc_front.jpg")), TILE_W * 6 // 10, IMG_H)
        selfie = fit(cv2.imread(str(d / "selfie.jpg")), TILE_W - card.shape[1], IMG_H)
        tile = np.full((IMG_H + TEXT_H, TILE_W, 3), 255, np.uint8)
        tile[:IMG_H] = np.hstack([card, selfie])
        cv2.putText(tile, c["case_id"][:48], (8, IMG_H + 24), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (30, 30, 30), 1)
        line = f"label: {c['test_label']}   expected: {c['expected_decision']}"
        colour = (90, 90, 90)
        r = results.get(c["case_id"])
        if r:
            face = r["face_score"] and f"{float(r['face_score']):.2f}"
            line += f"   got: {r['got']}   face: {face or '-'}"
            colour = (40, 140, 40) if r["ok"] == "True" else (30, 30, 200)
        cv2.putText(tile, line, (8, IMG_H + 52), cv2.FONT_HERSHEY_SIMPLEX, 0.5, colour, 1)
        cv2.rectangle(tile, (0, 0), (TILE_W - 1, IMG_H + TEXT_H - 1), (200, 200, 200), 1)
        tiles.append(tile)

    while len(tiles) % COLS:
        tiles.append(np.full_like(tiles[0], 255))
    rows = [np.hstack(tiles[i:i + COLS]) for i in range(0, len(tiles), COLS)]
    sheet = np.vstack(rows)
    out = base / "contact_sheet.jpg"
    cv2.imwrite(str(out), sheet, [cv2.IMWRITE_JPEG_QUALITY, 88])
    print(out)


if __name__ == "__main__":
    main()
