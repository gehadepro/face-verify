# Identity verification POC

Internal research prototype for verifying a **Saudi national ID or a passport + selfie**.
Based on `../halal_matchmaking_app_plan.md`.

> Testing only. Use synthetic or consented images (Saudi PDPL applies during testing).
> Nothing is approved automatically. Every clean session goes to a human reviewer.

## What it does

1. Tester uploads the document image(s) and a selfie, and enters the fields: typed in, or pasted from the manual Copilot analysis.
2. The API checks capture quality, Saudi ID rules or passport MRZ check digits, age ≥ 18, expiry, duplicates, face similarity and passive liveness.
3. The decision engine returns **retry**, **reject** or **manual_review**.
4. A reviewer looks at the evidence and the checks, decides, and can delete the evidence. Every action is in the audit log.
5. The report page exports a CSV and shows FMR/FNMR (face) and APCER/BPCER (liveness) at any threshold, using the test labels.

## Face match

Two models combined: **SFace** (YuNet face finder) and **AuraFace v1** (SCRFD face finder, mirror-image averaging),
the best free setup in the benchmark (AUC 0.998; 93.6% of real people accepted when 1 stranger in 1,000 gets
through). Code: `api/app/checks/face.py`. Thresholds:
`api/app/checks/face_calibration.json`, made from our internal benchmark scores.

| Result | Combined score | Meaning |
|---|---|---|
| `match` | ≥ 3.12 | Strangers reach this about 1 time in 1,000 |
| `review` | 2.20 – 3.12 | A person compares the photos |
| `no_match` | < 2.20 | Probably different people |
| `retry` | — | No face found in one of the photos |

**Simple endpoint** (nothing stored): `POST /v1/face/verify` with form files `id_photo` and `selfie`, header
`X-API-Key`. Returns the decision, the combined score, both models' raw scores and the time taken.

```bash
curl -H "X-API-Key: $API_KEY" -F id_photo=@passport.jpg -F selfie=@selfie.jpg https://<host>/v1/face/verify
```

The full session flow uses the same engine (check `face_similarity`). OpenCV stays on 4.x (same as the
benchmark); OpenCV 5 changes the networks' engine and could shift the scores.

**Tester page** at `/`: tabs **Face check**, **Live face check**, **Read an ID card**, **Full check** and **My checks**. **Face check**: two upload boxes and a **Check** button, with the result as "Same person", "Not sure" or
"Different people". **Read an ID card**: see below. Colleagues need only the link: the server runs the check itself (`POST /app/verify`), so no
API key or session ID is involved. Set `TESTER_CODE` in `.env` to make them enter a code once (the browser
remembers it).

## ID card reading (Arab national IDs)

One photo of a national ID card in; out: the **country**, the **ID number** and whether it passes that country's
rules, the facts the number holds (Egypt: birth date, gender, governorate; UAE: birth year) compared with what is
printed on the card, and the text read. **Advisory only:** nothing is accepted or rejected, and nothing is stored
(the audit line holds the country, the number's status and the time, never the number).

- Reader: **PaddleOCR Arabic** (PP-OCRv5 mobile), the best of six free programs in our tests; about 5 s per card on
  a normal processor. If nothing useful is read, the photo is read again turned 180°, 90° and 270°.
- Rules: `api/app/checks/id_rules.py`, for 18 Arab countries. Tested on real cards: Egypt, UAE, Palestine (check
  digits confirmed), Tunisia and Morocco (format only). The others are written but untested.
- ٦/٩ fix: the reader sometimes confuses the Arabic digits ٦ and ٩. If a number fails its check digit and
  swapping exactly one ٦/٩ makes it pass, that number is shown, marked as corrected (`corrected_from` holds the
  misread). Never for countries without a check digit, never more than one swap, and not if a pair of ٦/٩ swaps
  would also pass (then two digits may be misread). Egypt's check digit misses some ٦/٩ misreads in the birth
  year's tens digit or the governorate code (when the check digit is 1), so those pass without any correction.
- Known weak points: small or blurry photos, Egyptian card backs, and printed Egyptian birth dates (often misread,
  so a "disagrees" there is not reliable yet).
- Install: `requirements-id.txt` (PaddleOCR; `start.sh` installs it). It's optional: without it, or with
  `ID_READER=false`, the face check works and the ID endpoints answer 503. The models (~20 MB) download on first start.

**Endpoint:** `POST /v1/id/read` with form file `id_photo`, header `X-API-Key`. On the tester page: the
**Read an ID card** tab (link ending in `/#id`).

## Full check (selfie + ID card)

Selfie + ID front (+ optional ID back) in one run: `api/app/full_check.py`. Out: one summary and every check.
Advisory only: nobody is approved or rejected, nothing is stored (except on the tester page when SharePoint saving is on, see below).

| Summary | When |
|---|---|
| **Everything matches** | every check passed (notes allowed) |
| **A person should look** | the face isn't a clear match, front and back numbers differ, under 18, … |
| **Retake a photo** | no face found, the card's country or ID number couldn't be read |

Checks: **Face** (selfie vs the photo on the ID front), **Country**, **ID number** (check digit, ٦/٩ fix; the back's
number is used if the front's can't be read), **Front and back** (same number on both sides, when the back is
given), **Age 18+** (from the birth date inside the ID number; UAE numbers hold only the year), **Card details**
(printed birth date/gender vs the number; the number counts, so a difference is only a note: the printed text was
probably misread).

**Endpoint:** `POST /v1/full-check` with form files `selfie`, `id_front`, optional `id_back`, header `X-API-Key`.
On the tester page: the **Full check** tab (link ending in `/#full`).

## Live check (head moves, tester page only)

Full check tab → **Use camera (live check)**: look straight, then three moves in random order (turn left, turn right, blink), going back
to the middle between them. The straight picture becomes the selfie. Uploading a selfie still works; the result then says the live check
was not done. The result gets a **Live check** row: pass, or "A person should look" if the face seems flat.

- It runs **in the visitor's browser** with Google's MediaPipe (free, Apache-2.0). Our server only hands out the files, and the
  camera video never leaves the device. Rules and limits: `api/app/static/live_check.js` (`LIMITS`, at the top).
- `scripts/download_models.py` gets the files (~22 MB, pinned version, checksums). Without them the camera button is hidden.
- MediaPipe tries to send usage statistics (no photos) to Google; the page's security header blocks that.
- A turn counts when the nose moves far enough between the sides of the face **and** the face stays wide. A flat photo must be tilted so far
  for the first that it fails the second. Measured on photos of real people: every 30° head turn passed, no simulated flat photo did, and about 1 in 500 simulated photos
  of a curved print did, for a single picture (a check needs at least two turns).
- **Not caught:** deepfakes, fake cameras, live video calls; a video replay may get through if its moves happen to fit. A skilled person can fake
  the result, because it's made in their own browser. Fine for testing; look at it again before real users.

**Live face check** tab (opens first; link ending in `/#live`): the live check + a face photo cropped from the ID, for people who don't want to upload the
whole card. Only faces are compared (`POST /app/verify`); nothing on the ID is read. No selfie upload there: the live check is required.

## My checks (tester page)

After each check, the visitor's photos and result are listed under **My checks**: open, delete one, delete all; at most 20. They're kept only in that
browser tab, encrypted (AES-GCM; the key goes when the tab closes, and leftovers are deleted at the next visit). Nobody else sees them, and the
server keeps nothing. Anyone using the open tab can see them. Code: `api/app/static/my_checks.js`.

## Run on GitHub Codespaces (free test server)

Repo: `github.com/gehadepro/face-verify` → **Code → Codespaces → Create codespace on main**, then in the terminal:

```bash
bash poc/api/start.sh
```

It installs what is missing, downloads the models (~320 MB, on GitHub's machine), creates `poc/api/.env` with random
keys the first time (later starts reuse them), tries to make port 8000 public, prints the links, and starts the
server. To run the tests: `cd poc/api && pytest -q`.

**It starts by itself:** `.devcontainer/devcontainer.json` runs `start.sh` whenever the codespace starts or wakes up
(log: `/tmp/face-server.log`), and `start.sh` restarts the server if it crashes. If the tester page stops working,
open github.com/codespaces (a phone browser works too) and click the codespace: the server is back after about a
minute, with the same link. Running `bash poc/api/start.sh` while it's already running just prints the links.
An existing codespace picks this up after **Command Palette → Codespaces: Rebuild Container** (or create a new one).

If the port stays private: **Ports** tab → right-click 8000 → **Port Visibility → Public**. Share the printed
tester-page link. Free personal accounts get about 60 hours a month on the 2-core machine; it stops after 30
minutes idle by default (up to 4 hours: github.com/settings/codespaces → Default idle timeout). Sample or
consenting photos only: the servers are outside Saudi Arabia.

## Saving tester photos to SharePoint (testing only, off by default)

When set up, every photo checked on the tester page is also saved to one SharePoint folder, so the results can be
rechecked by eye. The page tells visitors so. The `/v1/...` API never saves anything. Code: `api/app/sharepoint_save.py`.

File names: `2026-12-27_153200_EGY_a1b2c3_valid_id_front.jpg` = time (UTC), country (`XX` = unknown), a random code shared
by the photos of one check, the result, and which photo. `valid` = Everything matches / Same person / ID number accepted;
`invalid` = anything else. Hidden photo data (location, phone model) is removed. If SharePoint doesn't answer after 3
retries the photo is dropped; the audit log (`sharepoint_save`) counts saved and failed photos. Photos that could not be checked at
all (e.g. a server error) are not saved.

**Setup, once** (steps 3 and 4 need a Global Administrator or Privileged Role Administrator; to see your role:
entra.microsoft.com → Users → your account → Assigned roles):

1. **Folder:** create `Doc - Face Verification Test` in the site's Documents. Before the first photo: folder → **Manage access** →
   stop inheriting / remove everyone except the people who should see ID photos.
2. **App:** entra.microsoft.com → **App registrations** → **New registration**, name `DocAndFace tester upload`, single tenant,
   no redirect address. Note the **Application (client) ID** and **Directory (tenant) ID**.
3. **Permission:** in the app → **API permissions** → Add → Microsoft Graph → **Application permissions** → `Sites.Selected` →
   **Grant admin consent**. By itself this opens no site.
4. **Allow that one site:** the admin opens Graph Explorer (developer.microsoft.com/graph/graph-explorer), signs in,
   accepts `Sites.FullControl.All` under *Modify permissions*, and sends a **POST** to
   `https://graph.microsoft.com/v1.0/sites/<SITE_ID>/permissions` with:

   ```json
   {"roles": ["write"], "grantedToIdentities": [{"application": {"id": "<CLIENT_ID>", "displayName": "DocAndFace tester upload"}}]}
   ```

   `<SITE_ID>` comes from **GET** `https://graph.microsoft.com/v1.0/sites/<company>.sharepoint.com:/sites/<site name>` (the `id`).
   The app can then write anywhere in that site, not only in the folder; a separate site just for tests is stricter.
5. **Secret:** in the app → **Certificates & secrets** → New client secret, 6 months. Copy its **Value** (shown once).
6. **Codespace:** github.com/settings/codespaces → **Secrets** → add these with access to this repository, then stop and start
   the codespace: `SP_TENANT_ID`, `SP_CLIENT_ID`, `SP_CLIENT_SECRET`, `SP_SITE_ID` (and `SP_FOLDER` only for another
   folder name). Never put them in git, `.env` or a chat.

Check: `/health` shows `"saves_photos": true` when all settings are present (it doesn't test them). Run one check with a
sample photo and look in the folder. If nothing arrives: `grep SharePoint /tmp/face-server.log`; "sign-in" means a wrong
ID or secret, "upload answered HTTP 403" means step 3 or 4 is missing, 404 a wrong site ID.
To switch it off, delete one of the secrets and restart. When testing ends, delete the folder, the secret and the app.

## Run with Docker (recommended for our own machine)

```powershell
cd poc
copy .env.example .env        # then fill in EVIDENCE_KEY, FINGERPRINT_SECRET, keys, DB password
docker compose build          # also downloads the face models (~320 MB) into the image
docker compose up -d
```

- Reviewer UI: http://localhost:8501
- API docs: http://localhost:8000/docs
- Tests: `docker compose run --rm api pytest -q`

## Run without Docker (SQLite)

```powershell
cd poc\api
python -m venv .venv; .venv\Scripts\activate
pip install -r requirements.txt
python scripts/download_models.py models
copy ..\.env.example .env      # fill in the keys; DATABASE_URL defaults to SQLite
pytest -q
uvicorn app.main:app --port 8000

# second terminal
cd poc\ui
pip install -r requirements.txt
$env:SUBMITTER_KEY="<API_KEY>"; $env:REVIEWER_KEY="<REVIEWER_KEY>"
streamlit run Home.py --server.address localhost
```

## Test data

No real IDs needed. Put face photos (people who agreed, 2+ photos each: one for the "ID", one as the selfie) in
`testdata/faces/<person_name>/`, then with the API running:

```powershell
cd poc\testdata
..\api\.venv\Scripts\python.exe make_testset.py      # -> testdata/generated/ (cards marked SPECIMEN - TEST)
..\api\.venv\Scripts\python.exe run_testset.py       # sends every case to the API, prints expected vs actual
..\api\.venv\Scripts\python.exe contact_sheet.py     # -> testdata/generated/contact_sheet.jpg
```

## Liveness model (optional)

Without a model file, liveness shows as `not_available`. To add Minivision's MiniFASNetV2 (Apache-2.0):
follow the steps in `api/scripts/export_minifasnet_onnx.py`, then copy `minifasnet_v2_80x80.onnx` into `api/models/`.
Check its scores on a few known live/attack selfies before trusting them: the preprocessing must match the original repo.

## Layout

```
api/app/main.py            REST API (sessions, evidence, fields, run, review, audit, report)
api/app/pipeline.py        runs all checks for a session
api/app/decision.py        rules engine (auto-approve disabled)
api/app/checks/            quality, saudi_id, mrz, common (age/expiry), face, liveness, duplicates
api/app/storage.py         encrypted local evidence storage (SharePoint adapter can replace it)
api/tests/                 pytest
ui/                        Streamlit: New verification, Review queue, Report
```

## Known limits

- POC auth uses shared API keys. Replace with real accounts before any wider use.
- Tables are created on startup. Add Alembic migrations before the schema needs to change on real data.
- Face thresholds come from public benchmark data (61 people, no Egyptian or Saudi data). Check them on our own
  labelled test sessions (Report page) before relying on them. Liveness scores are uncalibrated.
- Valid checksums and MRZ check digits show consistency, **not** that a document is genuine.
- One still selfie cannot prove liveness. The live check on the tester page makes photo tricks harder; it isn't proof either.
