"""Testing only: saves the tester page's photos to one SharePoint folder, so the results can be rechecked by eye.

Off unless all SP_* settings are set (see README). Runs after the visitor has the answer. Photos go from memory to
SharePoint; this module writes nothing to the server's disk. Only the tester page uses it, never the /v1 API.
"""

import datetime as dt
import logging
import secrets
import threading
import time
from urllib.parse import quote

import httpx

from .checks.quality import encode_jpeg, load_upload
from .config import Settings

log = logging.getLogger("uvicorn.error")

LOGIN = "https://login.microsoftonline.com"
GRAPH = "https://graph.microsoft.com/v1.0"
RETRY_WAITS = (2, 5, 15)  # seconds before each retry


def photo_names(photos: dict[str, bytes], valid: bool, country: str | None) -> dict[str, str]:
    """photo kind -> file name, e.g. 2026-12-27_153200_EGY_a1b2c3_valid_id_front.jpg (time in UTC). The photos of one
    check share the start of the name, so they sort together. Never holds an ID number or a person's name."""
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d_%H%M%S")
    start = f"{stamp}_{country or 'XX'}_{secrets.token_hex(3)}_{'valid' if valid else 'invalid'}"
    return {kind: f"{start}_{kind}.jpg" for kind in photos}


class SharePointSaver:
    def __init__(self, settings: Settings, transport: httpx.BaseTransport | None = None, waits=RETRY_WAITS):
        s = settings
        self.tenant, self.client_id, self.secret = s.sp_tenant_id, s.sp_client_id, s.sp_client_secret
        self.site, self.folder = s.sp_site_id, s.sp_folder.strip("/")
        self.enabled = all((self.tenant, self.client_id, self.secret, self.site, self.folder))
        self._waits = waits
        self._lock = threading.Lock()
        self._token, self._token_until = "", 0.0
        self._http = httpx.Client(timeout=60, transport=transport) if self.enabled else None

    def close(self) -> None:
        if self._http:
            self._http.close()

    def _get_token(self) -> str:
        with self._lock:
            if time.monotonic() >= self._token_until:
                r = self._http.post(f"{LOGIN}/{self.tenant}/oauth2/v2.0/token", data={
                    "grant_type": "client_credentials", "client_id": self.client_id,
                    "client_secret": self.secret, "scope": "https://graph.microsoft.com/.default"})
                r.raise_for_status()
                body = r.json()
                self._token = body["access_token"]
                self._token_until = time.monotonic() + int(body.get("expires_in", 3600)) - 300
            return self._token

    def _put(self, name: str, jpeg: bytes) -> None:
        url = f"{GRAPH}/sites/{self.site}/drive/root:/{quote(self.folder)}/{quote(name)}:/content"
        r = self._http.put(url, content=jpeg,
                           headers={"Authorization": f"Bearer {self._get_token()}", "Content-Type": "image/jpeg"})
        if r.status_code == 401:
            self._token_until = 0.0  # get a fresh token on the next try
        r.raise_for_status()

    def _save_one(self, name: str, data: bytes) -> bool:
        try:
            jpeg = encode_jpeg(load_upload(data))  # drops the photo's hidden data (GPS, phone model)
        except ValueError:
            return False
        for wait in (*self._waits, None):
            try:
                self._put(name, jpeg)
                return True
            except (httpx.HTTPError, ValueError, KeyError) as exc:
                # Status and step only: no URL details, secrets or response text in the log
                if isinstance(exc, httpx.HTTPStatusError):
                    step = "sign-in" if exc.request.url.host in LOGIN else "upload"
                    why = f"{step} answered HTTP {exc.response.status_code}"
                else:
                    why = type(exc).__name__
                log.warning("SharePoint save failed: %s%s", why, "" if wait is None else f"; retrying in {wait} s")
            if wait is not None:
                time.sleep(wait)
        return False

    def save(self, photos: dict[str, bytes], valid: bool, country: str | None) -> tuple[int, int]:
        """Returns (saved, failed). Never raises for a failed upload: that photo is dropped."""
        names = photo_names(photos, valid, country)
        saved = sum(self._save_one(names[kind], data) for kind, data in photos.items())
        return saved, len(photos) - saved
