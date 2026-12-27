// Live check with head moves, on the visitor's own device. Google's MediaPipe (served by our server, Apache-2.0) finds
// the face points; the rules below decide. Our server does no liveness work, so a skilled person could fake the result.
// Aims to catch printed photos and still photos on a screen. Does not catch deepfakes, fake cameras or live video calls.

export const LIMITS = {
  // turn = nose offset / half the face width. Measured on photos of real people: a 30 degree head turn gave 0.51 or more,
  // a flat photo tilted up to 55 degrees gave 0.34 at most. A curved photo can reach 0.45 and more,
  // but only tilted so far that the face gets narrow: real heads kept 0.82 or more of their width, nearly all photos under 0.8.
  straight: 0.2,       // first picture: |turn| below this = looking straight (faces aren't symmetrical: up to 0.15 seen)
  back: 0.15,          // between moves: this close to the person's own straight position
  turned: 0.45,        // |turn| above this = turned ...
  wide: 0.8,           // ... if the face also keeps this much of its width (width / height, compared with looking straight)
  blinkShut: 0.5, blinkOpen: 0.3,
  flat: 0.02,          // leftover after fitting a flat plane, / face height; below = looks like a flat photo (real heads: 0.031 or more at 30 degrees)
  minFace: 0.2, maxFace: 0.75,   // face width / short side of the picture
  minLight: 45,        // average brightness, 0-255
  holdStraightMs: 600, holdMoveMs: 350, moveMs: 8000, lostMs: 500,
  jump: 0.7,           // face centre moving more than this many face widths between two pictures
  maxGapMs: 300,       // ... if they are this close in time
  moves: 3, tries: 5,
};

export const MOVE_NAMES = { left: "Turn left", right: "Turn right", blink: "Blink" };

/** 3 random moves: neighbours differ, at most one blink (so there is always a turn for the flat-photo test). */
export function pickMoves(n = LIMITS.moves, random = secureRandom) {
  for (;;) {
    const m = Array.from({ length: n }, () => ["left", "right", "blink"][Math.floor(random() * 3)]);
    if (m.every((x, i) => i === 0 || x !== m[i - 1]) && m.filter(x => x === "blink").length <= 1) return m;
  }
}
function secureRandom() { return crypto.getRandomValues(new Uint32Array(1))[0] / 2 ** 32; }

// ---------------------------------------------------------------- measuring one face

const NOSE = 1, SIDE_A = 234, SIDE_B = 454, TOP = 10, CHIN = 152;
const PLANE_POINTS = Array.from({ length: 117 }, (_, i) => i * 4);   // spread over the whole face
const dist = (p, q) => Math.hypot(p.x - q.x, p.y - q.y);

/** points: face points in pixels of the un-mirrored picture. turn > 0 = towards the visitor's own left
 *  (the right side of the picture). On a flat photo the nose keeps its place between the sides, so turn stays near 0. */
export function measure(points, blink = 0) {
  let a = points[SIDE_A], b = points[SIDE_B];
  if (a.x > b.x) [a, b] = [b, a];
  const width = dist(a, b), ax = (b.x - a.x) / width, ay = (b.y - a.y) / width;
  const centre = { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 }, n = points[NOSE];
  const turn = ((n.x - centre.x) * ax + (n.y - centre.y) * ay) / (width / 2);
  return { turn, width, height: dist(points[TOP], points[CHIN]), centre, blink, plane: PLANE_POINTS.map(i => points[i]) };
}

/** How badly the turned face fits "the same flat picture, seen from another angle". Near 0 = flat. */
export function flatness(straight, turned) {
  const H = fitPlane(straight.plane, turned.plane);
  if (!H) return 0;
  let sum = 0;
  straight.plane.forEach((p, i) => {
    const w = H[6] * p.x + H[7] * p.y + 1, q = turned.plane[i];
    sum += ((H[0] * p.x + H[1] * p.y + H[2]) / w - q.x) ** 2 + ((H[3] * p.x + H[4] * p.y + H[5]) / w - q.y) ** 2;
  });
  return Math.sqrt(sum / straight.plane.length) / turned.height;
}

/** Least-squares homography (8 numbers, last one = 1) from points p to q. */
function fitPlane(p, q) {
  const norm = pts => {
    const mx = pts.reduce((s, a) => s + a.x, 0) / pts.length, my = pts.reduce((s, a) => s + a.y, 0) / pts.length;
    const s = Math.sqrt(2) / (pts.reduce((t, a) => t + Math.hypot(a.x - mx, a.y - my), 0) / pts.length || 1);
    return { mx, my, s, pts: pts.map(a => ({ x: (a.x - mx) * s, y: (a.y - my) * s })) };
  };
  const P = norm(p), Q = norm(q), M = Array.from({ length: 8 }, () => new Array(9).fill(0));
  P.pts.forEach(({ x, y }, i) => {
    const u = Q.pts[i].x, v = Q.pts[i].y;
    for (const r of [[x, y, 1, 0, 0, 0, -u * x, -u * y, u], [0, 0, 0, x, y, 1, -v * x, -v * y, v]])
      for (let j = 0; j < 8; j++) for (let k = 0; k < 9; k++) M[j][k] += r[j] * r[k];
  });
  for (let c = 0; c < 8; c++) {                                       // Gauss-Jordan
    let best = c;
    for (let r = c + 1; r < 8; r++) if (Math.abs(M[r][c]) > Math.abs(M[best][c])) best = r;
    if (Math.abs(M[best][c]) < 1e-12) return null;
    [M[c], M[best]] = [M[best], M[c]];
    for (let r = 0; r < 8; r++) if (r !== c) {
      const f = M[r][c] / M[c][c];
      for (let k = c; k < 9; k++) M[r][k] -= f * M[c][k];
    }
  }
  const h = M.map((row, i) => row[8] / row[i]);
  // undo the normalisation: Tq^-1 * H * Tp
  const mul = (A, B) => [0, 1, 2].map(i => [0, 1, 2].map(j => A[i][0] * B[0][j] + A[i][1] * B[1][j] + A[i][2] * B[2][j]));
  const R = mul(mul([[1 / Q.s, 0, Q.mx], [0, 1 / Q.s, Q.my], [0, 0, 1]], [[h[0], h[1], h[2]], [h[3], h[4], h[5]], [h[6], h[7], 1]]),
                [[P.s, 0, -P.s * P.mx], [0, P.s, -P.s * P.my], [0, 0, 1]]).flat();
  return R.slice(0, 8).map(x => x / R[8]);
}

// ---------------------------------------------------------------- the steps

/** Feed it one picture's faces at a time; it says what to show next. No camera or page in here, so it can be tested. */
export class LiveSession {
  constructor({ pick = pickMoves, limits = LIMITS } = {}) {
    this.L = limits; this.pick = pick; this.tries = 0; this.restart();
  }

  restart(why = "") {
    this.moves = this.pick(); this.index = 0; this.phase = "straight"; this.why = why;
    this.since = null; this.moveStart = null; this.shut = false; this.wrongSince = null;
    this.reference = null; this.flat = []; this.peak = 0; this.last = null; this.lastSeen = null;
    this.tries++;
    if (this.tries > this.L.tries) this.phase = "failed";
    return this.say(why, { restarted: true });
  }

  say(hint, extra = {}) {
    return { phase: this.phase, move: this.phase === "move" ? this.moves[this.index] : null, done: this.index, total: this.moves.length, hint, ...extra };
  }

  held(ok, now, ms) {
    if (!ok) { this.since = null; return false; }
    this.since ??= now;
    return now - this.since >= ms;
  }

  /** faces: list of measure() results. shortSide: of the picture, in pixels. light: average brightness. */
  step(faces, now, shortSide, light = 128) {
    const L = this.L;
    if (this.phase === "done" || this.phase === "failed") return this.say("");
    const started = this.reference !== null;

    if (faces.length !== 1) {
      this.since = null;
      if (faces.length > 1) return started ? this.restart("Only one face, please. Starting again.") : this.say("Only one face, please.");
      if (started && this.lastSeen !== null && now - this.lastSeen > L.lostMs) return this.restart("Your face went out of view. Starting again.");
      return this.say(started ? "Keep your face in the oval" : "Put your face in the oval");
    }
    // after the straight picture, turns are measured from this person's own straight position (faces aren't symmetrical)
    const f = started ? { ...faces[0], turn: faces[0].turn - this.reference.turn } : faces[0];
    if (started && this.last && now - this.lastSeen < L.maxGapMs && dist(f.centre, this.last.centre) > L.jump * this.last.width)
      return this.restart("The picture jumped. Starting again.");
    this.last = f; this.lastSeen = now;

    if (this.phase === "straight") {
      const size = f.width / shortSide;
      const hint = light < L.minLight ? "Too dark: face a light" : size < L.minFace ? "Come closer" : size > L.maxFace ? "Move back a little"
        : Math.abs(f.turn) > L.straight ? "Look straight at the camera" : f.blink > L.blinkOpen ? "Keep your eyes open" : "";
      if (this.held(!hint, now, L.holdStraightMs)) {
        this.reference = f; this.since = null; this.phase = "move"; this.moveStart = now;
        return this.say("", { takeSelfie: true });
      }
      return this.say(hint || "Hold still");
    }

    if (this.phase === "back") {           // back to the middle before the next move
      if (now - this.moveStart > L.moveMs) return this.restart("That took too long. Starting again with new moves.");
      if (Math.abs(f.turn) < L.back && f.blink < L.blinkOpen) { this.phase = "move"; this.moveStart = now; this.since = null; this.shut = false; }
      return this.say(this.phase === "back" ? "Good. Look straight again" : "");
    }

    const move = this.moves[this.index];
    if (now - this.moveStart > L.moveMs) return this.restart("That took too long. Starting again with new moves.");
    let finished = false, hint = "";
    if (move === "blink") {
      if (f.blink > L.blinkShut && Math.abs(f.turn) < L.turned) this.shut = true;
      finished = this.shut && f.blink < L.blinkOpen;
    } else {
      const toLeft = move === "left" ? f.turn : -f.turn;     // how far it went in the asked direction
      if (toLeft < -L.turned) {
        this.wrongSince ??= now;
        if (now - this.wrongSince > L.holdMoveMs) return this.restart("That was the other side. Starting again with new moves.");
      } else this.wrongSince = null;
      const wide = (f.width / f.height) / (this.reference.width / this.reference.height);
      const turned = toLeft > L.turned && wide > L.wide;
      if (toLeft > L.turned && !turned) hint = "A little less far";
      if (turned) this.peak = Math.max(this.peak, flatness(this.reference, f));
      finished = this.held(turned, now, L.holdMoveMs);
      if (finished) { this.flat.push(this.peak); this.peak = 0; }
    }
    if (!finished) return this.say(hint);
    this.index++; this.since = null; this.wrongSince = null; this.moveStart = now;
    if (this.index === this.moves.length) { this.phase = "done"; return this.say("Done", { result: this.result() }); }
    this.phase = "back";
    return this.say("Good. Look straight again");
  }

  result() {
    const depth = Math.min(...this.flat);
    return { status: depth < this.L.flat ? "review" : "pass", moves: this.moves, depth: +depth.toFixed(4), depthFrom: this.L.flat, tries: this.tries };
  }
}

// ---------------------------------------------------------------- camera and screen

let landmarkerPromise = null;
async function makeLandmarker(base, delegate) {
  const { FaceLandmarker, FilesetResolver } = await import(base + "vision_bundle.mjs");
  const fileset = await FilesetResolver.forVisionTasks(base.replace(/\/$/, ""));
  return FaceLandmarker.createFromOptions(fileset, {
    baseOptions: { modelAssetPath: base + "face_landmarker.task", delegate },
    runningMode: "VIDEO", numFaces: 2, outputFaceBlendshapes: true,
  });
}
function getLandmarker(base) {
  landmarkerPromise ??= makeLandmarker(base, "GPU").catch(() => makeLandmarker(base, "CPU")).catch(e => { landmarkerPromise = null; throw e; });
  return landmarkerPromise;
}

const CAMERA_ERRORS = {
  NotAllowedError: "The camera is blocked. Allow it for this page in your browser's settings, or upload a selfie instead.",
  NotFoundError: "No camera was found. Upload a selfie instead.",
  NotReadableError: "The camera is being used by another app. Close it and try again.",
};
const ARROWS = { left: "←", right: "→", blink: "👁" };   // the preview is a mirror, so left is on the left

const HTML = `
  <div class="lc-view"><video playsinline muted></video><div class="lc-oval"></div><div class="lc-arrow" aria-hidden="true"></div></div>
  <p class="lc-say" aria-live="assertive"></p><p class="lc-hint" aria-live="polite"></p><div class="lc-dots" aria-hidden="true"></div>
  <div class="lc-buttons"><button type="button" class="primary lc-again" hidden>Try again</button><button type="button" class="ghost lc-cancel">Cancel</button></div>`;

function toPoints(landmarks, w, h) { return landmarks.map(p => ({ x: p.x * w, y: p.y * h })); }
function blinkOf(shapes) {
  const v = n => shapes?.categories.find(c => c.categoryName === n)?.score ?? 0;
  return Math.min(v("eyeBlinkLeft"), v("eyeBlinkRight"));
}

/** Opens the camera window. Resolves to {selfie: File, live: result}, or null if cancelled. */
export function runLiveCheck(base) {
  const dialog = document.createElement("dialog");
  dialog.className = "lc"; dialog.innerHTML = HTML;
  document.body.appendChild(dialog);
  const $ = c => dialog.querySelector(c), video = $("video");
  let stream = null, frame = 0, closed = false;

  return new Promise(resolve => {
    const stop = () => { cancelAnimationFrame(frame); stream?.getTracks().forEach(t => t.stop()); stream = null; };
    const finish = value => { if (closed) return; closed = true; stop(); dialog.close(); dialog.remove(); resolve(value); };
    dialog.addEventListener("cancel", e => { e.preventDefault(); finish(null); });
    $(".lc-cancel").addEventListener("click", () => finish(null));
    $(".lc-again").addEventListener("click", () => start());
    const problem = msg => { stop(); $(".lc-say").textContent = "The live check stopped"; $(".lc-hint").textContent = msg; $(".lc-arrow").textContent = ""; $(".lc-again").hidden = false; };

    async function start() {
      $(".lc-again").hidden = true; $(".lc-say").textContent = "Starting the camera…"; $(".lc-hint").textContent = "The first time can take up to a minute.";
      if (!navigator.mediaDevices?.getUserMedia) return problem("This browser can't open the camera here. Upload a selfie instead.");
      let landmarker;
      try {
        stream = await navigator.mediaDevices.getUserMedia({ audio: false, video: { facingMode: "user", width: { ideal: 1280 }, height: { ideal: 720 } } });
        if (closed) return stop();
        video.srcObject = stream; await video.play();
      } catch (e) { return closed ? undefined : problem(CAMERA_ERRORS[e.name] || "The camera could not be started. Upload a selfie instead."); }
      try { landmarker = await getLandmarker(base); }
      catch { return closed ? undefined : problem("The face tracker could not be loaded on this device. Upload a selfie instead."); }
      if (!closed) follow(landmarker);
    }

    function follow(landmarker) {
      const session = new LiveSession(), tiny = document.createElement("canvas"), selfie = document.createElement("canvas");
      tiny.width = tiny.height = 24;
      const tctx = tiny.getContext("2d", { willReadFrequently: true });
      let lastTime = -1, light = 128, lightAt = 0, noteUntil = 0;

      const loop = () => {
        if (closed || !stream) return;
        frame = requestAnimationFrame(loop);
        const w = video.videoWidth, h = video.videoHeight, now = performance.now();
        if (!w || video.currentTime === lastTime) return;
        lastTime = video.currentTime;
        if (now - lightAt > 300) {
          tctx.drawImage(video, w * .25, h * .15, w * .5, h * .7, 0, 0, 24, 24);
          const d = tctx.getImageData(0, 0, 24, 24).data; let s = 0;
          for (let i = 0; i < d.length; i += 4) s += .3 * d[i] + .59 * d[i + 1] + .11 * d[i + 2];
          light = s / 576; lightAt = now;
        }
        let out;
        try { out = landmarker.detectForVideo(video, now); }
        catch { landmarkerPromise = null; return problem("The face tracker stopped working on this device. Try again, or upload a selfie."); }
        const faces = out.faceLandmarks.map((l, i) => measure(toPoints(l, w, h), blinkOf(out.faceBlendshapes[i])));
        const s = session.step(faces, now, Math.min(w, h), light);
        dialog.dataset.turn = faces[0]?.turn.toFixed(3) ?? "";      // for tuning, seen in the browser's inspector
        dialog.dataset.blink = faces[0]?.blink.toFixed(2) ?? "";

        if (s.takeSelfie) {                                    // straight, eyes open, not mirrored
          const k = Math.min(1, 1280 / Math.max(w, h));
          selfie.width = Math.round(w * k); selfie.height = Math.round(h * k);
          selfie.getContext("2d").drawImage(video, 0, 0, selfie.width, selfie.height);
        }
        if (s.phase === "failed") return problem("It didn't work after several tries. Try again in better light, or upload a selfie.");
        if (s.restarted) noteUntil = now + 2500;
        $(".lc-say").textContent = s.phase === "move" ? MOVE_NAMES[s.move] : s.phase === "done" ? "Done" : "Look straight at the camera";
        $(".lc-hint").textContent = now < noteUntil ? session.why : s.hint;
        $(".lc-arrow").textContent = s.phase === "move" ? ARROWS[s.move] : "";
        $(".lc-arrow").dataset.move = s.move || "";
        $(".lc-dots").textContent = Array.from({ length: s.total }, (_, i) => i < s.done ? "●" : "○").join(" ");
        if (s.result) {
          stop();
          selfie.toBlob(b => finish({ selfie: new File([b], "live-selfie.jpg", { type: "image/jpeg" }), live: s.result }), "image/jpeg", 0.92);
        }
      };
      loop();
    }
    dialog.showModal();
    start();
  });
}
