import json
import os
import re

import requests

API_URL = os.getenv("API_URL", "http://localhost:8000").rstrip("/")
SUBMITTER_KEY = os.getenv("SUBMITTER_KEY", "dev-submitter-key")
REVIEWER_KEY = os.getenv("REVIEWER_KEY", "dev-reviewer-key")
REVIEWER_NAME = os.getenv("REVIEWER_NAME", "reviewer")


class ApiError(Exception):
    def __init__(self, status: int, text: str):
        super().__init__(f"API error {status}: {text}")
        self.status, self.text = status, text


def call(method: str, path: str, reviewer: bool = False, **kwargs) -> requests.Response:
    headers = {"X-API-Key": REVIEWER_KEY if reviewer else SUBMITTER_KEY}
    if reviewer:
        headers["X-Reviewer"] = REVIEWER_NAME
    r = requests.request(method, API_URL + path, headers=headers, timeout=120, **kwargs)
    if r.status_code >= 400:
        raise ApiError(r.status_code, r.text)
    return r


# ---- Copilot JSON -> form fields -------------------------------------------------

ALIASES = {
    "full_name": ["full_name", "name", "name_en", "full_name_en", "english_name", "holder_name", "name_english"],
    "document_number": ["document_number", "id_number", "national_id", "national_id_number", "passport_number",
                        "passport_no", "document_no", "id_no", "number"],
    "date_of_birth": ["date_of_birth", "dob", "birth_date", "birthdate"],
    "expiry_date": ["expiry_date", "expiry", "date_of_expiry", "expiration_date", "valid_until", "expires"],
    "nationality": ["nationality", "nationality_code"],
    "sex": ["sex", "gender"],
    "mrz_line1": ["mrz_line1", "mrz_line_1", "mrz1"],
    "mrz_line2": ["mrz_line2", "mrz_line_2", "mrz2"],
}
UNKNOWN = {"", "unknown", "null", "none", "n/a", "illegible", "unreadable"}


def extract_from_copilot(text: str) -> dict[str, str]:
    """Pull known fields out of whatever JSON shape Copilot returned. Unknown values are dropped."""
    cleaned = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.MULTILINE).strip()
    data = json.loads(cleaned)
    pool: dict[str, str] = {}

    def walk(obj):
        if isinstance(obj, dict):
            for k, v in obj.items():
                key = str(k).strip().lower().replace(" ", "_").replace("-", "_")
                if isinstance(v, dict) and "value" in v:
                    pool.setdefault(key, str(v["value"]))
                elif isinstance(v, (dict, list)):
                    if key == "mrz" and isinstance(v, list) and len(v) == 2:
                        pool.setdefault("mrz_line1", str(v[0]))
                        pool.setdefault("mrz_line2", str(v[1]))
                    walk(v)
                elif v is not None:
                    if key == "mrz" and isinstance(v, str) and "\n" in v:
                        l1, l2 = v.strip().splitlines()[:2]
                        pool.setdefault("mrz_line1", l1)
                        pool.setdefault("mrz_line2", l2)
                    pool.setdefault(key, str(v))
        elif isinstance(obj, list):
            for item in obj:
                walk(item)

    walk(data)
    out = {}
    for field, names in ALIASES.items():
        for n in names:
            if n in pool and pool[n].strip().lower() not in UNKNOWN:
                out[field] = pool[n].strip()
                break
    return out
