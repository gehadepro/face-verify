import hashlib
import hmac


def document_fingerprint(secret: str, country: str, number: str) -> str:
    """Keyed hash so duplicates can be matched without keeping the ID number in clear."""
    if not secret:
        raise RuntimeError("FINGERPRINT_SECRET is not set (see .env.example)")
    normalized = "".join(number.upper().split()).replace("-", "")
    msg = f"{country.upper()}|{normalized}".encode()
    return hmac.new(secret.encode(), msg, hashlib.sha256).hexdigest()
