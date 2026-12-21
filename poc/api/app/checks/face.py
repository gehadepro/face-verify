"""1:1 face comparison: document portrait vs selfie, with two models combined.

Live scores are on the same scale as our internal benchmark. A change to this pipeline changes the scores.

Models (all free for commercial use; confirm the model cards again before production):
  - YuNet face finder (MIT) + SFace matcher (Apache-2.0), OpenCV Zoo
  - SCRFD-10G face finder + AuraFace v1 matcher (Apache-2.0), fal/AuraFace-v1 on Hugging Face

Each model gives a cosine score. Each score is put on a common scale (how far above a typical stranger pair it
is, in standard deviations) and the two are averaged: the "combined" score. On 94,500 benchmark pairs this
setup has AUC 0.998 and accepts 93.6% of real people when 1 stranger in 1,000 gets through.

Decision zones on that score (thresholds from face_calibration.json):
  match     score >= threshold at 1 stranger in 1,000
  review    between the 1-in-100 and 1-in-1,000 thresholds
  no_match  below the 1-in-100 threshold
If only one model can be used (model file missing, or its face finder found no face), that model alone is
scored with its own thresholds, put on the same scale.
"""

import json
import threading
from pathlib import Path

import cv2
import numpy as np

from . import CheckResult, failed, passed, warned

SFACE = "SFace (YuNet)"
AURA = "AuraFace (SCRFD + flip)"
MAX_SIDE = 1280
ROTATIONS = [None, cv2.ROTATE_90_CLOCKWISE, cv2.ROTATE_90_COUNTERCLOCKWISE, cv2.ROTATE_180]
ARCFACE_DST = np.array([[38.2946, 51.6963], [73.5318, 51.5014], [56.0252, 71.7366],
                        [41.5493, 92.3655], [70.7299, 92.2041]], np.float32)
MIN_DOC_FACE_PX = 60

# Faces are rows of 15 numbers: x, y, w, h, 5 landmarks (eye, eye, nose, mouth, mouth; image-left first), score.


def fit(img: np.ndarray) -> np.ndarray:
    h, w = img.shape[:2]
    s = MAX_SIDE / max(h, w)
    return cv2.resize(img, (int(w * s), int(h * s)), interpolation=cv2.INTER_AREA) if s < 1 else img


def upright(face: np.ndarray) -> bool:
    """Eyes roughly level and above the mouth: rejects sideways / upside-down detections."""
    (ax, ay), (bx, by), _, (m1x, m1y), (m2x, m2y) = face[4:14].reshape(5, 2)
    angle = abs(np.degrees(np.arctan2(by - ay, bx - ax)))
    return angle < 30 and (ay + by) / 2 < (m1y + m2y) / 2


def large_faces(faces: list, shape) -> list:
    """Faces at least half the size of the largest one, nearest the centre first."""
    h, w = shape[:2]
    big = max(f[2] * f[3] for f in faces)
    cands = [f for f in faces if f[2] * f[3] >= 0.5 * big]
    return sorted(cands, key=lambda f: (f[0] + f[2] / 2 - w / 2) ** 2 + (f[1] + f[3] / 2 - h / 2) ** 2)


def zone(score: float, review_from: float, match_from: float) -> str:
    if score >= match_from:
        return "match"
    return "review" if score >= review_from else "no_match"


def unit(x: np.ndarray) -> np.ndarray:
    return x / np.linalg.norm(x)


class FaceEngine:
    def __init__(self, models_dir: str, yunet_file: str, sface_file: str,
                 scrfd_file: str = "", auraface_file: str = "", calibration_file: str = ""):
        d = Path(models_dir)
        paths = {k: d / f for k, f in (("yunet", yunet_file), ("sface", sface_file),
                                       ("scrfd", scrfd_file), ("aura", auraface_file)) if f}
        has = {k: p.is_file() for k, p in paths.items()}
        cal_path = Path(calibration_file) if calibration_file else Path(__file__).with_name("face_calibration.json")
        self.calibration = json.loads(cal_path.read_text(encoding="utf-8")) if cal_path.is_file() else None

        self.use_sface = has.get("yunet", False) and has.get("sface", False)
        self.use_aura = has.get("scrfd", False) and has.get("aura", False)
        if self.calibration is None:      # no calibration: scores can't be judged, so don't score at all
            self.use_sface = self.use_aura = False
        self.available = self.use_sface or self.use_aura
        self.combined = self.use_sface and self.use_aura
        self.model_version = "+".join(
            [f"{yunet_file}+{sface_file}"] * self.use_sface + [f"{scrfd_file}+{auraface_file}+flip"] * self.use_aura
        ) or "none"

        self._lock = threading.Lock()  # OpenCV DNN objects are not thread-safe
        self._anchors: dict = {}
        self._scrfd_big_ok = True
        if self.use_sface:
            self._yunet = cv2.FaceDetectorYN.create(str(paths["yunet"]), "", (320, 320), 0.6, 0.3, 5000)
            self._sface = cv2.FaceRecognizerSF.create(str(paths["sface"]), "")
        if self.use_aura:
            self._scrfd = cv2.dnn.readNetFromONNX(str(paths["scrfd"]))
            self._aura = cv2.dnn.readNetFromONNX(str(paths["aura"]))
            try:
                self._detect_scrfd_at(np.zeros((960, 1280, 3), np.uint8), 1280)
            except Exception:   # model with a fixed 640 input: use the 640 pass only
                self._scrfd_big_ok = False

    def status(self) -> dict:
        return {"sface": self.use_sface, "auraface": self.use_aura, "combined": self.combined,
                "calibration": self.calibration is not None}

    # ------------------------------------------------------------ face finders

    def _detect_yunet(self, img: np.ndarray) -> np.ndarray:
        self._yunet.setInputSize((img.shape[1], img.shape[0]))
        _, faces = self._yunet.detect(img)
        return faces if faces is not None else np.empty((0, 15), np.float32)

    def _detect_scrfd(self, img: np.ndarray) -> np.ndarray:
        """640 px pass; if it finds nothing (small face on a large ID scan), one 1280 px pass."""
        faces = self._detect_scrfd_at(img, 640)
        if len(faces) == 0 and self._scrfd_big_ok and max(img.shape[:2]) > 640:
            faces = self._detect_scrfd_at(img, 1280)
        return faces

    def _detect_scrfd_at(self, img: np.ndarray, size: int, thresh: float = 0.5, nms: float = 0.4) -> np.ndarray:
        """SCRFD decoding, following InsightFace's reference implementation."""
        h, w = img.shape[:2]
        scale = size / max(h, w)
        nh, nw = int(round(h * scale)), int(round(w * scale))
        canvas = np.zeros((size, size, 3), np.uint8)
        canvas[:nh, :nw] = cv2.resize(img, (nw, nh))
        self._scrfd.setInput(cv2.dnn.blobFromImage(canvas, 1 / 128, (size, size), (127.5, 127.5, 127.5), swapRB=True))
        outs = [o.reshape(-1, o.shape[-1]) for o in self._scrfd.forward(self._scrfd.getUnconnectedOutLayersNames())]
        by = {1: [], 4: [], 10: []}
        for o in outs:
            by[o.shape[1]].append(o)
        if not all(len(by[k]) == 3 for k in by):
            raise RuntimeError(f"unexpected SCRFD outputs: {[o.shape for o in outs]}")
        for k in by:
            by[k].sort(key=lambda o: -o.shape[0])  # largest grid first: strides 8, 16, 32
        boxes, kps, scores = [], [], []
        for stride, sc, bb, kp in zip((8, 16, 32), by[1], by[4], by[10]):
            g = size // stride
            if (stride, len(sc)) not in self._anchors:
                ys, xs = np.mgrid[:g, :g]
                c = np.stack([xs, ys], -1).reshape(-1, 2).astype(np.float32) * stride
                self._anchors[(stride, len(sc))] = np.repeat(c, len(sc) // (g * g), axis=0)
            c = self._anchors[(stride, len(sc))]
            keep = sc[:, 0] >= thresh
            if not keep.any():
                continue
            cc, d, k = c[keep], bb[keep] * stride, kp[keep].reshape(-1, 5, 2) * stride
            boxes.append(np.stack([cc[:, 0] - d[:, 0], cc[:, 1] - d[:, 1], cc[:, 0] + d[:, 2], cc[:, 1] + d[:, 3]], 1))
            kps.append((cc[:, None, :] + k).reshape(-1, 10))
            scores.append(sc[keep, 0])
        if not scores:
            return np.empty((0, 15), np.float32)
        boxes, kps, scores = np.concatenate(boxes) / scale, np.concatenate(kps) / scale, np.concatenate(scores)
        xywh = np.c_[boxes[:, :2], boxes[:, 2:] - boxes[:, :2]]
        idx = np.array(cv2.dnn.NMSBoxes(xywh.tolist(), scores.tolist(), thresh, nms)).flatten()
        return np.c_[xywh, kps, scores][idx].astype(np.float32)

    def _best_face(self, img: np.ndarray, detect) -> tuple[np.ndarray, np.ndarray, int] | None:
        """(image used, subject's face, number of large faces). The subject is the most central of the large
        upright faces, so a poster or a person in the background is not picked. Rotated copies are tried only
        when the photo as-is has no upright face."""
        for rot in ROTATIONS:
            im = fit(img if rot is None else cv2.rotate(img, rot))
            faces = [f for f in detect(im) if upright(f)]
            if faces:
                cands = large_faces(faces, im.shape)
                return im, cands[0], len(cands)
        return None

    # ------------------------------------------------------------ matchers

    def _feat_sface(self, im: np.ndarray, face: np.ndarray) -> np.ndarray:
        return unit(self._sface.feature(self._sface.alignCrop(im, face)).flatten())

    def _feat_aura(self, im: np.ndarray, face: np.ndarray) -> np.ndarray:
        """AuraFace embedding of the face and its mirror image, averaged."""
        M, _ = cv2.estimateAffinePartial2D(face[4:14].reshape(5, 2).astype(np.float32), ARCFACE_DST, method=cv2.LMEDS)
        aligned = cv2.warpAffine(im, M, (112, 112), borderValue=0)
        feats = []
        for a in (aligned, cv2.flip(aligned, 1)):
            self._aura.setInput(cv2.dnn.blobFromImage(a, 1 / 127.5, (112, 112), (127.5, 127.5, 127.5), swapRB=True))
            feats.append(unit(self._aura.forward().flatten()))
        return unit(feats[0] + feats[1])

    # ------------------------------------------------------------ scoring

    def _find(self, bgr: np.ndarray) -> dict:
        found = {}
        if self.use_sface:
            found[SFACE] = self._best_face(bgr, self._detect_yunet)
        if self.use_aura:
            found[AURA] = self._best_face(bgr, self._detect_scrfd)
        return found

    def _z(self, model: str, cosine: float) -> float:
        m = self.calibration["models"][model]
        return (cosine - m["impostor_mean"]) / m["impostor_std"]

    def _thresholds(self, models: list[str]) -> tuple[float, float]:
        """(review_from, match_from) on the common scale for the models actually scored."""
        if len(models) == 2:
            t = self.calibration["combined_thresholds"]
            return t["1_in_100"], t["1_in_1000"]
        m = self.calibration["models"][models[0]]
        return self._z(models[0], m["threshold_1_in_100"]), self._z(models[0], m["threshold_1_in_1000"])

    def verify(self, doc_bgr: np.ndarray, selfie_bgr: np.ndarray) -> dict:
        """Face match of two images. Returns a plain dict (also used by the /v1/face/verify endpoint):
        decision: match | review | no_match | retry | not_available."""
        if not self.available:
            return {"decision": "not_available", "reason": "Face models or calibration missing: run scripts/download_models.py",
                    "model_version": self.model_version}
        with self._lock:
            doc, selfie = self._find(doc_bgr), self._find(selfie_bgr)
            out = {"model_version": self.model_version, "document_face": any(doc.values()),
                   "selfie_face": any(selfie.values()),
                   "selfie_large_faces": max((r[2] for r in selfie.values() if r), default=0)}
            first = next((r for r in doc.values() if r), None)
            out["document_face_px"] = int(min(first[1][2], first[1][3])) if first else 0
            sel = selfie.get(SFACE) or selfie.get(AURA)
            out["_selfie_img"], out["_selfie_box"] = (sel[0], sel[1]) if sel else (None, None)
            if not out["document_face"] or not out["selfie_face"]:
                where = "the document photo" if not out["document_face"] else "the selfie"
                return {**out, "decision": "retry", "reason": f"No face found in {where}"}

            models, cosines = [], {}
            for m, feat in ((SFACE, self._feat_sface), (AURA, self._feat_aura)):
                if doc.get(m) and selfie.get(m):
                    f1 = feat(doc[m][0], doc[m][1])
                    f2 = feat(selfie[m][0], selfie[m][1])
                    cosines[m] = float(f1 @ f2)
                    models.append(m)
        if not models:  # each face finder found a face in only one of the two photos
            return {**out, "decision": "retry", "reason": "The face could not be found reliably in both photos"}

        score = sum(self._z(m, cosines[m]) for m in models) / len(models)
        review_from, match_from = self._thresholds(models)
        decision = zone(score, review_from, match_from)
        reason = {"match": "Same person (strangers reach this score about 1 time in 1,000)",
                  "review": "Unclear: a person should compare the photos",
                  "no_match": "Probably different people"}[decision]
        return {**out, "decision": decision, "reason": reason, "score": round(score, 3),
                "models_used": models, "match_from": round(match_from, 3), "review_from": round(review_from, 3),
                "sface_cosine": round(cosines[SFACE], 4) if SFACE in cosines else None,
                "auraface_cosine": round(cosines[AURA], 4) if AURA in cosines else None}

    def compare(self, doc_bgr: np.ndarray, selfie_bgr: np.ndarray) -> tuple[list[CheckResult], np.ndarray | None, np.ndarray | None]:
        """Session pipeline version. Returns (results, selfie image used, selfie face box) for the liveness check."""
        v = self.verify(doc_bgr, selfie_bgr)
        if v["decision"] == "not_available":
            return [CheckResult("face_similarity", "not_available", reason=v["reason"], model_version=v["model_version"])], None, None

        results: list[CheckResult] = []
        if not v["document_face"]:
            results.append(failed("face_on_document", "retry", "No face found on the document photo"))
        elif v["document_face_px"] < MIN_DOC_FACE_PX:
            results.append(warned("face_on_document", "Document portrait is very small; similarity may be unreliable",
                                  face_px=v["document_face_px"]))
        else:
            results.append(passed("face_on_document", face_px=v["document_face_px"]))

        if not v["selfie_face"]:
            results.append(failed("face_on_selfie", "retry", "No face found in the selfie"))
        elif v["selfie_large_faces"] > 1:
            results.append(warned("face_on_selfie", "Another face of similar size is in the selfie; the most central one was used",
                                  faces=v["selfie_large_faces"]))
        else:
            results.append(passed("face_on_selfie"))

        selfie_img, selfie_box = v["_selfie_img"], v["_selfie_box"]
        if v["decision"] == "retry":
            if v["document_face"] and v["selfie_face"]:
                results.append(CheckResult("face_similarity", "fail", reason=v["reason"], severity="retry",
                                           model_version=v["model_version"]))
            return results, selfie_img, selfie_box

        details = {k: v[k] for k in ("models_used", "match_from", "review_from", "sface_cosine", "auraface_cosine")}
        details["zone"] = v["decision"]
        status = {"match": "pass", "review": "warn", "no_match": "fail"}[v["decision"]]
        results.append(CheckResult("face_similarity", status, reason=v["reason"],
                                   severity="review" if status == "fail" else "",
                                   score=v["score"], details=details, model_version=v["model_version"]))
        return results, selfie_img, selfie_box
