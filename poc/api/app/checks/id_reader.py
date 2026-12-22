"""Read a national ID card photo: PaddleOCR Arabic (the winner of benchmark run 2) -> country -> ID number
check -> data in the number compared with the data printed on the card. Advisory only: no accept/reject.

PaddleOCR is optional (requirements-id.txt). Without it, or with ID_READER=false, `available` is False and the
endpoints answer 503. The settings below match the benchmark, so results there and here should agree.
The models (~20 MB) are fetched by PaddleOCR on first load and cached in ~/.paddlex.
"""
import threading
import time

import cv2
import numpy as np

from . import id_rules

MAX_SIDE = 1600   # the benchmark read photos at up to 1600 px
TURNS = ((180, cv2.ROTATE_180), (90, cv2.ROTATE_90_CLOCKWISE), (270, cv2.ROTATE_90_COUNTERCLOCKWISE))


def _useful(lines) -> bool:
    a = id_rules.analyse(lines)
    return a["country"] is not None and a["status"] in ("valid", "format_only")


class IdReader:
    def __init__(self, enabled: bool = True):
        self.enabled = enabled
        self.error: str | None = None
        self._ocr = None
        self._load_lock, self._run_lock = threading.Lock(), threading.Lock()
        try:
            import paddleocr  # noqa: F401
            self.installed = True
        except Exception:  # not installed, or a broken install
            self.installed = False

    @property
    def available(self) -> bool:
        return self.enabled and self.installed and self.error is None

    @property
    def ready(self) -> bool:
        return self._ocr is not None

    def status(self) -> dict:
        return {"enabled": self.enabled, "installed": self.installed, "ready": self.ready, "error": self.error}

    def _load(self):
        with self._load_lock:
            if self._ocr is None and self.error is None:
                try:
                    from paddleocr import PaddleOCR
                    self._ocr = PaddleOCR(text_detection_model_name="PP-OCRv5_mobile_det",
                                          text_recognition_model_name="arabic_PP-OCRv5_mobile_rec",
                                          use_doc_orientation_classify=False, use_doc_unwarping=False,
                                          use_textline_orientation=False, enable_mkldnn=False)
                except Exception as exc:
                    self.error = f"{type(exc).__name__}: {str(exc)[:300]}"
        return self._ocr

    def warm_up(self):
        """Load the models in the background, so the first card does not wait for the download."""
        if self.available:
            threading.Thread(target=self._load, daemon=True).start()

    def _lines(self, img: np.ndarray) -> list[tuple[str, float]]:
        with self._run_lock:              # one card at a time: PaddleOCR is not made for parallel calls
            r = list(self._ocr.predict(img))
        if not r or not len(r[0]["rec_texts"]):
            return []
        return [(str(t), float(s)) for t, s in zip(r[0]["rec_texts"], r[0]["rec_scores"])]

    def read(self, bgr: np.ndarray) -> dict:
        if self._load() is None:
            raise RuntimeError(self.error or "ID reader not available")
        t0 = time.perf_counter()
        h, w = bgr.shape[:2]
        k = min(1.0, MAX_SIDE / max(h, w))
        img = cv2.resize(bgr, (round(w * k), round(h * k)), interpolation=cv2.INTER_AREA) if k < 1 else bgr

        # read upright first; if nothing useful is found, try the other three directions (as in the benchmark)
        found, turned = self._lines(img), 0
        if not _useful([t for t, _ in found]):
            best, best_turn = found, 0
            for deg, rot in TURNS:
                x = self._lines(cv2.rotate(img, rot))
                xt = [t for t, _ in x]
                if _useful(xt):
                    best, best_turn = x, deg
                    break
                if id_rules.analyse(xt)["country"] and not id_rules.analyse([t for t, _ in best])["country"]:
                    best, best_turn = x, deg
            found, turned = best, best_turn

        card = id_rules.read_card([t for t, _ in found])
        c = card["country"]
        return {
            **card,
            "country_name": id_rules.COUNTRIES[c]["name"] if c else None,
            "rules_tested_on_real_cards": id_rules.COUNTRIES[c]["tested"] == "yes" if c else None,
            "has_check_digit": bool(c and id_rules.COUNTRIES[c]["check"]),
            "lines": [{"text": t, "confidence": round(s, 3)} for t, s in found],
            "turned_degrees": turned,
            "ms": int((time.perf_counter() - t0) * 1000),
        }
