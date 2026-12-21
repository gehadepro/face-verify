# Halal Matchmaking Application: Development and Identity Verification Plan

## 1. Executive summary

Build an Android and iOS halal matchmaking app for users in Egypt and GCC countries. Use a modular, self-hosted backend, start with fewer than 1,000 users, and develop an in-house identity verification pipeline. A temporary web interface is for internal testing only.

**Principles:** minimize additional development spending; do not commit to paid KYC/OCR services before testing; keep identity evidence private; do not confuse LLM visual analysis with proof of identity authenticity.

**Recommended MVP stack:** Flutter, Python/FastAPI, PostgreSQL, Docker Compose on company servers, and SharePoint for initially restricted document storage. Microsoft 365 Copilot is used for **manual** document experiments, not automated API verification. Face matching and liveness require separate, commercially usable self-hosted models to be evaluated.

## 2. Confirmed requirements and decisions

| Area | Decision |
|---|---|
| Platforms | Android and iOS; web for developer testing only |
| Market | Egypt and GCC |
| Documents | National IDs and passports |
| Minimum age | 18 |
| Initial scale | Fewer than 1,000 users |
| Verification strategy | Self-built, low-cost, staged evaluation |
| Initial ID analysis | Manually use Microsoft 365 Copilot on controlled SharePoint test images |
| Initial image storage | SharePoint |
| Face recognition | Prefer free, self-hosted, commercially usable model |
| Liveness | Most secure practical approach, to be tested |
| Failed/uncertain verification | Retry and manual review |
| Retention | Temporary, for reviews/disputes |
| Available services | Microsoft 365, Azure, Claude; API entitlements/costs unconfirmed |
| Extra development budget | $0 for now |
| Server specifications | Unknown; assess before deployment |

**Still proposed, not agreed:** verification required before messaging; phone OTP; profile fields; exact biometric models, thresholds, and retention durations.

## 3. Application modules and user journey

1. **Account and authentication:** phone number, OTP (test codes during development), session management, terms and privacy notice.
2. **Private identity verification:** document capture, field extraction, deterministic checks, face comparison, liveness, reviewer decision.
3. **Matchmaking profile:** display name, photos, biography, location, intentions, preferences, privacy settings.
4. **Discovery:** filter by eligibility and preferences; show profiles; like/pass.
5. **Matching:** create a match on mutual interest; enforce verification gate before messaging (proposed).
6. **Messaging and safety:** one-to-one text, block, report, unmatch, moderation.
7. **Administration:** review queue, appeals, audit trail, user moderation, evidence deletion.

Defer video calling, AI matchmaking, advanced ranking, and premium subscriptions until the core experience works.

## 4. Recommended technology stack and rationale

| Layer | Choice | Why / caveat |
|---|---|---|
| Mobile | Flutter + Dart | One Android/iOS codebase; good camera support |
| State management | Riverpod | Predictable feature state |
| Temporary verification test UI | Streamlit | Fast Python prototype, not a production frontend |
| Backend | FastAPI + Python | Integrates with document and biometric processing |
| ORM and migrations | SQLAlchemy + Alembic | Structured schema evolution |
| Database | PostgreSQL | Reliable relational transactions for accounts, likes and matches |
| Background jobs | Start with a simple worker; add Celery + Redis when needed | Avoid early infrastructure overhead |
| Storage | SharePoint initially | Existing access; benchmark permissions, latency, deletion and throttling before production |
| Manual AI research | Microsoft 365 Copilot | Analyze test documents manually; no assumed automation API |
| Face verification | Evaluate commercially licensed self-hosted face embedding models | Free code does not guarantee commercially usable model weights |
| Liveness | Randomized short video plus evaluated presentation-attack detection | Head turns alone do not prove liveness |
| Deployment | Docker Compose on company servers | Suitable for early scale; verify hardware and network access |
| HTTPS | Caddy or Nginx | TLS termination and reverse proxy |
| Testing | Pytest; Flutter integration tests; Playwright for temporary web UI if useful | Automated regression |
| CI | Existing company CI or GitHub Actions | No need for a complex deployment platform |

Do **not** select Azure Document Intelligence, commercial KYC, or paid LLM API processing yet. Azure and Claude access do not imply free API entitlements.

## 5. Architecture diagram

```mermaid
flowchart TD
  A[Flutter app: Android / iOS] -->|HTTPS REST / WebSocket| B[FastAPI modular backend]
  T[Internal Streamlit test UI] --> B
  B --> U[Accounts and sessions]
  B --> P[Profiles and preferences]
  B --> M[Discovery, likes and matches]
  B --> C[Messaging and moderation]
  B --> V[Verification orchestration]
  U --> DB[(PostgreSQL)]
  P --> DB
  M --> DB
  C --> DB
  V --> DB
  V --> S[Restricted SharePoint evidence]
  V --> W[Verification worker]
  W --> D[Document checks and country rules]
  W --> F[Face comparison]
  W --> L[Liveness / anti-spoofing]
  W --> R[Decision and review queue]
  R --> DB
  SP[Manual Copilot analysis of test samples] -.-> S
  SP -.-> R
```

**Boundary:** Matchmaking APIs read verification **status**, not raw ID images, ID numbers or biometric templates.

## 6. Suggested registration fields

### Stage A: Create an account
- Required: phone number, country of residence, age eligibility confirmation, terms acceptance and privacy notice.
- Optional: email for recovery.
- Proposed: phone OTP authentication without a password. Use test OTPs in development; production SMS delivery may cost money.

### Stage B: Private identity verification
- Legal name, date of birth, nationality, document issuing country, document type, ID/passport number, expiration where applicable.
- ID front/back as applicable or passport identity page; selfie/video liveness evidence.
- Verification consent and clear notice of biometric processing.
- Extract fields from the document, then ask users to confirm; edited fields should be rechecked.

### Stage C: Matchmaking profile
- Required (proposed): display name, gender, city/country, profile photo, marital status, marriage intention, preferred partner age range and location.
- Optional: biography, education, occupation, languages, marriage timeline, willingness to relocate, children/family plans, religious-practice preferences, family-involvement preferences and communication boundaries.
- Privacy controls: photo visibility, discoverability, block/report, and whether sensitive preferences are displayed.
- Avoid exposing legal name, ID number, date of birth, document photos or biometrics in the public profile.

## 7. Proposed identity verification pipeline

```mermaid
flowchart TD
  A[Capture ID or passport and selfie/video] --> B[Upload security and image quality]
  B --> C[Document type and issuing country]
  C --> D[Manual LLM extraction in initial experiment]
  D --> E[Deterministic field and country-rule checks]
  B --> F[ID portrait extraction]
  B --> G[Selfie / video face detection]
  F --> H[1:1 face similarity]
  G --> H
  G --> I[Challenge and anti-spoofing tests]
  E --> J[Evidence and rules engine]
  H --> J
  I --> J
  J --> K{Decision}
  K -->|Quality issue| R[Retry]
  K -->|Uncertain / suspicious| Q[Manual review]
  K -->|Validated against tested criteria| V[Verified]
  K -->|Policy failure| X[Reject / appeal]
```

### 7.1 Capture and quality
- National ID: front and back when applicable. Passport: identity page, including MRZ.
- Validate actual file type, image dimensions, size, orientation, blur, glare and document framing.
- Strip unnecessary metadata; store evidence with restrictive access and an expiration/deletion policy.

### 7.2 Manual Copilot research
1. Create a restricted SharePoint folder for consented or synthetic samples.
2. Establish ground-truth fields and expected outcomes before asking Copilot.
3. Ask Copilot to classify the document, transcribe Arabic/English fields, flag unreadable data and note visual anomalies.
4. Record the response, confidence/uncertainty notes, document type and reviewer corrections.
5. Compare against ground truth and log errors by document and country.
6. Keep manual Copilot results **advisory**; they do not prove a document is genuine or support unattended production approval.

Example prompt:

> Classify the issuing country and document type. Transcribe all readable fields exactly, including Arabic. Mark illegible or missing fields as unknown. Identify date or field inconsistencies and possible visible anomalies. Do not claim authenticity or invent missing values. Return JSON with fields, observations and uncertainties.

### 7.3 Country-specific rules
- Build separate validators for Egypt, Saudi Arabia, UAE, Kuwait, Qatar, Bahrain and Oman.
- Validate only documented, applicable rules: field formats, date plausibility, expiration, age, checksums and cross-field consistency.
- For passports, validate MRZ format and check digits following ICAO Doc 9303 where applicable.
- A structurally valid number is **not** proof of issuance or identity.

### 7.4 Document tampering research
- Start by logging visible anomalies, layout inconsistencies, image artifacts and contradictions.
- Evaluate with known altered and synthetic samples; do not assume an LLM reliably detects AI-generated or modified IDs.
- If this fails, investigate dedicated document-forensics tools or issuer-backed checks, with cost and coverage reviewed separately.

### 7.5 Face matching
1. Extract ID portrait and live selfie face.
2. Assess face quality and align crops.
3. Compute embeddings using an evaluated self-hosted model.
4. Compare 1:1 similarity and log scores.
5. Calibrate threshold using representative genuine and impostor pairs, measuring FMR and FNMR.

Do not set arbitrary 80%/90% thresholds. Verify commercial rights for both source code and pretrained weights before selecting a model.

### 7.6 Liveness
- Prototype a short randomized head-motion/video challenge **plus** a presentation-attack detection model.
- Test print attacks, screen replays, prerecorded video and synthetic camera feeds where feasible.
- Treat challenge completion alone as insufficient; validate presentation-attack detection and capture-channel security.

### 7.7 Decisions
| Signal | Suggested handling |
|---|---|
| Blurry/cropped capture | Retry |
| Missing or unreadable field | Retry or manual review |
| Inconsistent or expired document | Review or reject under published policy |
| Low face match | Retry/review; never infer identity from a single score |
| Liveness failure | Retry/review with attempt limits |
| Suspected tampering | Manual review |
| All validated checks pass | Eligible for verified status after acceptance testing |

Maintain reviewer identity, timestamps, evidence references, decision reasons, appeal path and deletion events in audit logs.

## 8. Test strategy and acceptance gates

Build a consented/synthetic research set with Egyptian and GCC IDs, passports, genuine matching selfies, mismatches, blurry images, expired documents, altered images and replay attempts. A first set of 100–200 documents is useful for discovery **but not sufficient for production biometric validation**.

Track:
- Document classification and field-level exact-match accuracy.
- Arabic transcription errors, date and number accuracy, hallucinated fields.
- Country-rule false accepts and false rejects.
- Face false-match and false-non-match rates by representative conditions.
- Liveness attack detection and bona fide rejection rates.
- Manual-review rate, retries, latency and marginal cost.

**Acceptance gates:** no automated identity approval until the face model, liveness system and document checks are independently tested; the decision engine is audited; and data protection and licensing are reviewed. If a critical failure persists, evaluate a specialized component rather than replacing the whole pipeline.

## 9. Database outline

| Table | Contents |
|---|---|
| users, sessions | Account and authentication state |
| profiles, preferences, profile_photos | Matchmaking information |
| verification_sessions | Verification state and timestamps |
| identity_documents | Restricted metadata and storage references |
| verification_checks | Per-check results, model versions and evidence |
| verification_reviews | Human review and appeals |
| likes, matches | Mutual-interest workflow |
| conversations, messages | Communication |
| blocks, reports | User safety |
| audit_logs | Administrative/security events |

Keep sensitive evidence out of profile endpoints and logs; encrypt data and use least-privilege access.

## 10. Matchmaking MVP

- Start with deterministic eligibility filters: minimum age, account state, preferred age range, geography, stated partner preferences and blocked users.
- Rank eligible candidates using simple transparent criteria; no ML recommender required initially.
- Mutual likes create a match; messaging eligibility checks verification status (proposed rule).
- Add block, report, unmatch, rate limiting and moderation from the beginning.

## 11. Security, privacy and operations

- HTTPS; secret management; backups; least-privilege service accounts; audit logs.
- Restricted SharePoint libraries with explicit reviewer access; do not use public sharing links.
- Minimize raw biometric storage and access; separate evidence from user-facing data.
- Temporary retention for disputes/reviews: define a documented period after legal/privacy review, then automate deletion.
- Check Egypt and each GCC launch market's privacy, biometric and cross-border processing requirements before handling real users' IDs.
- Obtain explicit informed consent for test subjects and provide a deletion route.
- Verify company server OS, CPU/RAM/GPU, storage, Docker support and network exposure before deployment.

## 12. Phased implementation roadmap

| Phase | Rough duration | Deliverable |
|---|---|---|
| 1. Requirements and threat model | 1 week | Product rules, privacy assumptions, architecture and decision log |
| 2. Copilot + SharePoint document experiments | 2–3 weeks | Structured extraction results and failure catalog |
| 3. Verification research prototype | 3–5 weeks | Rules, face matching, liveness and review UI |
| 4. Backend foundation | 2–3 weeks | Auth, schemas, roles, APIs |
| 5. Flutter MVP | 4–6 weeks | Registration, profiles, discovery |
| 6. Matching and messaging | 3–4 weeks | Likes, matches, text chat and safety controls |
| 7. Verification integration | 2–3 weeks | End-to-end sessions and review workflow |
| 8. Security/QA and pilot | 5–8 weeks | Controlled release and issue resolution |

Some phases overlap. Rough small-team target: 4–6 months for a controlled MVP, potentially longer for credible production verification across all countries.

### First five weeks
- **Week 1:** SharePoint test area, sample consent, ground truth, result template and country/document inventory.
- **Week 2:** Manual Copilot extraction, error analysis and basic validation rules.
- **Week 3:** Evaluate legally usable self-hosted face matching and collect genuine/impostor metrics.
- **Week 4:** Prototype liveness and presentation-attack tests.
- **Week 5:** Integrate a Streamlit reviewer prototype and exportable test report.

## 13. Cost controls

- Prefer existing company servers, open-source application frameworks and existing Microsoft 365/SharePoint access.
- Do not assume Copilot subscription enables an automated verification API.
- Do not assume Azure or Claude APIs are free merely because accounts exist.
- Use development OTPs; production SMS, app-store accounts, infrastructure power/maintenance and compliance may incur costs.
- Before adding a service, document the observed failure, measured improvement, licensing and cost per 1,000 verifications.

## 14. Decision log

| Decision | Status | Reason / next action |
|---|---|---|
| Flutter | Recommended | Single mobile codebase |
| FastAPI | Recommended | Python AI integration |
| PostgreSQL | Recommended | Simple transactional model |
| Modular monolith | Recommended | Appropriate initial scale |
| Company servers | Confirmed | Hardware inventory pending |
| SharePoint images | Confirmed initially | Review production suitability |
| Copilot manual analysis | Confirmed initially | Measure errors; not automated verification |
| Azure Document Intelligence | Deferred | Evaluate only if evidence warrants |
| Commercial KYC | Not selected | Self-built priority |
| Self-hosted face model | Direction confirmed | Select commercially usable weights and benchmark |
| Liveness method | Proposed | Randomized video + evaluated anti-spoofing |
| Face/liveness thresholds | Pending | Empirical calibration required |
| Phone OTP | Proposed | Production SMS cost unresolved |
| Verification gate before messaging | Proposed | Product decision pending |
| Temporary evidence retention | Confirmed principle | Exact period requires policy/legal review |
| Registration/profile fields | Proposed | Validate with product team |

## 15. Open questions before production

1. Should users verify before browsing, matching, or messaging?
2. Which country/document types are in the first pilot, rather than all Egypt + GCC at once?
3. What are the server specifications and commercial model licensing options?
4. Who reviews failed/uncertain cases, and within what turnaround time?
5. What are the exact retention/deletion and consent rules per launch market?
6. How will production OTP delivery be funded?

**First milestone:** a restricted, auditable verification research prototype that tests document analysis, country rules, face matching and liveness without pretending that manual LLM inspection proves identity authenticity.
