r"""Send every generated test case through the running API and compare with the expected outcome.

Usage:  ..\api\.venv\Scripts\python.exe run_testset.py [--set generated] [--api http://localhost:8000]
Keys are read from ..\api\.env (API_KEY). Results also appear on the Report page.
"""

import argparse
import csv
import json
from pathlib import Path

import requests

HERE = Path(__file__).resolve().parent


def read_env(path: Path) -> dict:
    env = {}
    if path.is_file():
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip()
    return env


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--set", default=str(HERE / "generated"))
    ap.add_argument("--api", default="http://localhost:8000")
    args = ap.parse_args()

    env = read_env(HERE.parent / "api" / ".env")
    h = {"X-API-Key": env.get("API_KEY", "dev-submitter-key")}
    base = Path(args.set)
    cases = json.loads((base / "manifest.json").read_text(encoding="utf-8"))

    rows, ok_count = [], 0
    for c in cases:
        r = requests.post(f"{args.api}/sessions", headers=h, json={
            "document_type": "saudi_national_id", "test_label": c["test_label"], "note": f"testset:{c['case_id']}"})
        r.raise_for_status()
        sid = r.json()["id"]
        for kind in ("doc_front", "selfie"):
            with open(base / c["case_id"] / f"{kind}.jpg", "rb") as fh:
                requests.post(f"{args.api}/sessions/{sid}/evidence", headers=h, data={"kind": kind},
                              files={"file": (f"{kind}.jpg", fh, "image/jpeg")}).raise_for_status()
        requests.put(f"{args.api}/sessions/{sid}/fields", headers=h,
                     json={"fields": c["fields"], "source": "typed"}).raise_for_status()
        res = requests.post(f"{args.api}/sessions/{sid}/run", headers=h).json()

        checks = {x["name"]: x for x in res["checks"]}
        problems = []
        if res["decision"] != c["expected_decision"]:
            problems.append(f"decision {res['decision']} != {c['expected_decision']}")
        for name, status in c["expected_checks"].items():
            got = checks.get(name, {}).get("status")
            if got != status:
                problems.append(f"{name} {got} != {status}")
        unexpected_fails = [n for n, x in checks.items() if x["status"] == "fail" and n not in c["expected_checks"]
                            and n != "duplicate_document"]
        if unexpected_fails:
            problems.append("also failed: " + ", ".join(unexpected_fails))
        ok = not problems or (len(problems) == 1 and problems[0].startswith("also failed") and res["decision"] == c["expected_decision"])
        ok_count += ok
        face = checks.get("face_similarity", {}).get("score")
        rows.append({"case_id": c["case_id"], "label": c["test_label"], "expected": c["expected_decision"],
                     "got": res["decision"], "face_score": face, "ok": ok, "problems": "; ".join(problems),
                     "session_id": sid})
        print(f"{'OK  ' if ok else 'FAIL'} {c['case_id']:<45} {res['decision']:<14} face={face}  {'; '.join(problems)}")

    out = base / "results.csv"
    with open(out, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)

    print(f"\n{ok_count}/{len(rows)} cases as expected. Details: {out}")
    gen = [r["face_score"] for r in rows if r["label"] == "genuine" and r["face_score"] is not None]
    imp = [r["face_score"] for r in rows if r["label"] == "impostor" and r["face_score"] is not None]
    if gen:
        print(f"genuine face scores:  min {min(gen):.3f}  max {max(gen):.3f}  (n={len(gen)})")
    if imp:
        print(f"impostor face scores: min {min(imp):.3f}  max {max(imp):.3f}  (n={len(imp)})")


if __name__ == "__main__":
    main()
