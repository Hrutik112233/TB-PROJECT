# Technical Specification — TB Screening Web App

Version: 0.1 (draft)
Source requirements: `TB Screening Web App — PRD.pdf` (FR-x, NFR-x, §x refer to it)
Plan: `PLAN.md` · Repo rules: `CLAUDE.md`

This is a screening-support and referral tool. It does not diagnose TB. Every result view, export, and API response that carries a risk output includes the disclaimer field defined in §5.4.

---

## 1. System overview

```
┌──────────────┐  HTTPS/JSON   ┌────────────────┐  HTTP (internal)  ┌───────────────────┐
│ Web frontend │ ────────────▶ │ Backend API     │ ───────────────▶ │ ML inference svc   │
│ (React SPA)  │ ◀──────────── │ (FastAPI)       │ ◀─────────────── │ (FastAPI)          │
└──────────────┘               │                │                   │ audio + symptom +  │
                               │  │             │                   │ fusion + uncertainty│
                               │  ▼             │                   └───────────────────┘
                               │ Postgres       │
                               │ Object storage │ (S3-compatible; audio only)
                               └────────────────┘
```

Responsibilities:

| Component | Owns | Does not own |
|---|---|---|
| Frontend | Screens, client-side validation, audio capture, polling for results | Authorization decisions, storage of PHI beyond session |
| Backend API | Auth, RBAC, encounter lifecycle, file orchestration, audit log, queueing, reporting | Model code, feature extraction |
| ML service | Audio + symptom pipelines, fusion model, uncertainty logic, model registry | User sessions, persistence of encounters |
| Postgres | Users, encounters, symptoms, audio metadata, model outputs, referrals, audit log | Audio bytes |
| Object storage | Audio files (WAV) | Any metadata |

---

## 2. Glossary

| Term | Meaning |
|---|---|
| Encounter | One screening visit for one patient: audio + symptoms + result + optional referral |
| Patient ID | Site-issued pseudonymous identifier. Never a name, phone number, or national ID |
| Recording | One cough clip (3–5 per encounter) |
| Segment | A detected cough event inside a recording |
| Risk category | `LOW`, `ELEVATED`, `HIGH`, `UNCERTAIN` |
| Confidence band | `HIGH`, `LOW` (drives the UI flag) |
| Model version | Semantic version + content hash of a trained artifact set |
| Referral | Recommendation to confirmatory testing and, once logged, the test ordered |

---

## 3. Roles and permissions

| Permission | Health Worker | Clinician | Admin | Researcher |
|---|:-:|:-:|:-:|:-:|
| Create encounter (own site) | ✔ | | ✔ | |
| Upload/record audio (own encounters) | ✔ | | | |
| Submit symptoms | ✔ | | | |
| View encounter list | own | site | site | de-identified |
| View encounter detail (with audio playback) | own | site | | |
| View encounter detail (metadata only) | own | site | site | |
| Mark referral | own | site | | |
| Confirm / override referral + note | | ✔ | | |
| Create / deactivate users, assign roles | | | ✔ (own site) | |
| Dashboard (aggregate) | | | ✔ (own site) | ✔ (all, de-identified) |
| Export aggregate CSV | | | ✔ | ✔ |
| Model version + performance | | | ✔ | ✔ |
| Read audit log | | | ✔ (own site) | ✔ |

Rules:
- Every endpoint enforces role and site scope on the backend.
- A user belongs to exactly one site. Researchers have `site_id = NULL` and a `scope = all`.
- Deactivated users cannot log in. Existing tokens expire within 15 minutes.

---

## 4. Data model

All timestamps are UTC `timestamptz`. IDs are UUIDv4 unless noted. All tables have `created_at`.

### 4.1 Tables

**sites**
| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| code | text unique | Short site code, e.g. `WRD-01` |
| name | text | |
| region | text | |
| symptom_schema_version | text | Points to a symptom field set in config |
| active | bool | |

**users**
| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| email | citext unique | Login identifier |
| password_hash | text | argon2id |
| full_name | text | Staff name; not patient data |
| role | enum(`health_worker`,`clinician`,`admin`,`researcher`) | |
| site_id | uuid FK → sites, nullable | Null for researchers |
| active | bool default true | |
| failed_login_count | int default 0 | |
| locked_until | timestamptz null | Set after 5 failed logins for 15 min |

**encounters**
| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| site_id | uuid FK | |
| created_by | uuid FK → users | Health worker |
| patient_pseudo_id | text | Format validated against site config; unique per site among open encounters is not required (repeat visits allowed) |
| age_years | smallint | 0–120 |
| sex | enum(`female`,`male`,`other`,`unknown`) | |
| status | enum(`draft`,`submitted`,`queued`,`processing`,`complete`,`failed`) | See §6.1 |
| encounter_date | date | Visit date (local to site) |
| created_at / updated_at | timestamptz | |

**recordings**
| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| encounter_id | uuid FK | |
| seq | smallint | 1–5 |
| source | enum(`browser`,`upload`) | |
| object_key | text | Object storage key; never exposed to the client |
| sample_rate_hz | int | After conversion |
| duration_s | numeric(6,2) | |
| quality | jsonb | `{silence_ratio, clipping_ratio, noise_level, passed, reasons[]}` |
| sha256 | text | Integrity check |

Constraint: at most 5 recordings per encounter; `(encounter_id, seq)` unique.

**symptom_responses**
| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| encounter_id | uuid FK unique | One row per encounter |
| schema_version | text | |
| answers | jsonb | Keys from schema; values typed per §5.3 |
| complete | bool | False while a draft |
| updated_at | timestamptz | |

**model_versions**
| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| version | text | e.g. `1.0.0` |
| artifact_hash | text unique | SHA-256 of the artifact bundle |
| training_data_version | text | Dataset identifier from `docs/data.md` |
| config_snapshot | jsonb | Thresholds, feature params, seeds |
| metrics | jsonb | Held-out and external metrics (§8) |
| status | enum(`candidate`,`active`,`retired`) | Exactly one `active` at a time |
| created_at | timestamptz | |

**results**
| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| encounter_id | uuid FK | |
| model_version_id | uuid FK | Required (FR-19, §9) |
| risk_probability | numeric(5,4) | 0–1 |
| risk_score | smallint | 0–100 (`round(probability × 100)`) |
| risk_category | enum(`LOW`,`ELEVATED`,`HIGH`,`UNCERTAIN`) | |
| confidence_band | enum(`HIGH`,`LOW`) | Drives FR-16 flag |
| confidence_reasons | jsonb | Why confidence is low (e.g. `["branches_disagree","near_threshold"]`) |
| factors | jsonb | Ordered list of contributing factors (§5.5) |
| recommendation | enum(`NO_REFERRAL`,`REFER_CONFIRMATORY`,`REVIEW_REQUIRED`) | |
| stage_timings_ms | jsonb | Per pipeline stage |
| created_at | timestamptz | Immutable after insert |

Rule: results are append-only. A rerun creates a new row. The "current" result is the latest by `created_at`.

**referrals**
| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| encounter_id | uuid FK | |
| result_id | uuid FK | Result that triggered it |
| status | enum(`recommended`,`referred`,`completed`,`declined`) | |
| test_type | enum(`sputum_smear`,`genexpert`,`chest_xray`,`other`) null | Set when referred |
| test_type_other | text null | Required if `other` |
| referred_by | uuid FK → users | |
| referred_at | timestamptz | |
| completed_at | timestamptz null | |

**reviews** (clinician decisions)
| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| encounter_id | uuid FK | |
| reviewer_id | uuid FK → users | Must be clinician |
| original_recommendation | enum | Copied from the result at review time |
| decision | enum(`CONFIRM`,`OVERRIDE`) | |
| new_recommendation | enum null | Required if override |
| note | text | Required if override |
| created_at | timestamptz | Append-only |

**audit_log** (append-only)
| Column | Type | Notes |
|---|---|---|
| id | bigserial PK | |
| occurred_at | timestamptz | |
| actor_id | uuid null | Null for system actions |
| actor_role | text | |
| site_id | uuid null | |
| action | text | See §9.2 |
| object_type | text | |
| object_id | uuid null | |
| model_version_id | uuid null | Set for risk outputs |
| request_id | uuid | Ties to HTTP request |
| ip_address | inet null | |
| details | jsonb | Never contains audio bytes, symptom values, or patient IDs |

Enforcement: the application DB role has `INSERT` and `SELECT` on `audit_log` only. A trigger rejects `UPDATE` and `DELETE`.

### 4.2 Indexes (minimum)

- `encounters (site_id, created_by, encounter_date DESC)`
- `encounters (site_id, status)`
- `results (encounter_id, created_at DESC)`
- `results (risk_category, confidence_band)` for clinician filters
- `referrals (encounter_id, status)`
- `audit_log (occurred_at)`, `audit_log (object_type, object_id)`

### 4.3 Retention

- Config key `retention.audio_days` and `retention.encounter_years`. Defaults are set per site and documented in `docs/data.md`. Do not hard-code values.
- A nightly job deletes expired audio objects and marks the `recordings` row `purged_at`. It keeps the metadata row so results remain traceable.
- Encounter deletion is a soft delete (`deleted_at`) with a scheduled hard delete after the retention period. Audit rows are kept per the retention policy in `docs/data.md`.

---

## 5. Domain rules

### 5.1 Audio capture and validation (FR-5, FR-6)

Accepted input:
- Browser: `audio/webm` or `audio/wav` from `MediaRecorder`, converted server-side to WAV.
- Upload: WAV or MP3, ≤ 10 MB per file.

Conversion target: mono, 16 kHz, 16-bit PCM WAV.

Quality checks (values in config, defaults shown are placeholders to tune):

| Check | Fails when | Reason code |
|---|---|---|
| Minimum duration | total audio < `min_total_s` (default 3 s) | `TOO_SHORT` |
| Silence | silence ratio > `max_silence_ratio` (default 0.8) | `MOSTLY_SILENT` |
| Clipping | clipping ratio > `max_clip_ratio` (default 0.01) | `CLIPPED` |
| Noise | noise floor > `max_noise_db` | `TOO_NOISY` |
| Cough presence | no segment detected | `NO_COUGH_DETECTED` |

Rules:
- A recording that fails a check is stored with `quality.passed = false` and is not sent to the model.
- An encounter can be submitted only when at least 3 recordings pass. Otherwise the UI prompts re-recording (FR-6).
- Recordings are stored in object storage before quality checks run, so a failed check never loses the original.

### 5.2 Patient identifier (FR-3, FR-4)

- Format: site-specific regex from config (e.g. `^WRD01-[0-9]{5}$`).
- Rejected inputs: anything matching a name pattern is not blocked automatically, but the UI shows an explicit warning and the field has a "contains no personal names" hint. Final check is manual at the site.
- Age: integer 0–120. Sex: enum.

### 5.3 Symptom schema (FR-8, FR-9, FR-11)

Baseline fields (config-driven; `symptom_schema_version = 2026.1`):

| Key | Type | Allowed values |
|---|---|---|
| `cough_duration_weeks` | int | 0–52 |
| `fever` | bool | — |
| `fever_duration_days` | int | 0–365, required if `fever = true` |
| `night_sweats` | bool | — |
| `weight_loss` | bool | — |
| `chest_pain` | bool | — |
| `fatigue` | bool | — |
| (site extras) | per config | per config |

Rules:
- Missing values are stored as `null`, not coerced to `false`. The pipeline encodes `null` as an explicit "unknown" token (see CLAUDE.md, symptom pipeline).
- Partial save: `PUT /encounters/{id}/symptoms` accepts any subset and sets `complete` only when all required keys are present.
- Submission requires `complete = true`.

### 5.4 Disclaimer

Every result response includes:

```json
"disclaimer": "Screening support only. This result does not diagnose tuberculosis. Confirm with clinical assessment and laboratory testing."
```

The frontend renders it on the results screen, the clinician review screen, and every export.

### 5.5 Contributing factors (NFR-7)

Each result includes 3–5 factors, ordered by absolute contribution:

```json
{
  "source": "audio" | "symptoms" | "fusion",
  "feature": "cough_duration_weeks",
  "label": "Cough lasting more than 3 weeks",
  "direction": "increases_risk" | "decreases_risk",
  "strength": "strong" | "moderate" | "weak",
  "value": "6 weeks"
}
```

- `label` is plain-language, written from a config table mapping feature keys to phrases. Staff-facing labels are reviewed by the supervisor.
- `strength` is computed from the normalized contribution (thresholds in config).
- An audio factor never shows raw model internals. It describes the signal in words (e.g. "Cough sounds closer to the pattern of the training cases with confirmed TB").

### 5.6 Risk categories and recommendation

Inputs: `risk_probability` from fusion, `confidence_band`, and config thresholds.

Mapping (thresholds in `model_versions.config_snapshot`, not hard-coded):

| Condition | `risk_category` | `recommendation` |
|---|---|---|
| `confidence_band = LOW` | `UNCERTAIN` | `REVIEW_REQUIRED` |
| `risk_probability ≥ t_high` | `HIGH` | `REFER_CONFIRMATORY` |
| `t_elevated ≤ risk_probability < t_high` | `ELEVATED` | `REFER_CONFIRMATORY` |
| `risk_probability < t_elevated` | `LOW` | `NO_REFERRAL` |

Rules:
- `UNCERTAIN` takes precedence over the probability bands.
- `t_high` and `t_elevated` are chosen on the validation set. `t_elevated` is set so that sensitivity meets the target in §8.4.
- The recommendation is advisory. A clinician can override it (§7.4).

### 5.7 Confidence band

`LOW` when any of these hold (thresholds in config):
- `|risk_probability − decision_threshold| < δ`
- audio and symptom branches disagree: their directions differ and each is beyond ±ε
- audio recording count that passed quality < 4
- symptom `complete = false` at submission (not allowed by §5.3; defensive check)

`confidence_reasons` lists which conditions fired.

---

## 6. State machines

### 6.1 Encounter status

```
draft ──submit──▶ submitted ──enqueue──▶ queued ──start──▶ processing ──ok──▶ complete
                                                    │
                                                    └──error──▶ failed ──retry──▶ queued
```

- `draft`: may edit demographics, recordings, symptoms.
- `submitted`: locked. No edits. Recordings and symptoms are frozen.
- `queued`: ML service unavailable or busy. Background worker retries with exponential backoff (1 s, 2 s, 4 s … cap 5 min). User notified in-app and by status field.
- `processing`: ML call in flight.
- `complete`: result row exists.
- `failed`: after 5 retries or permanent error (e.g. corrupt audio). Clinician alerted. Data retained.

### 6.2 Referral status

```
recommended ──mark referred──▶ referred ──complete──▶ completed
     │
     └──health worker declines──▶ declined
```

A declined referral keeps its audit record. A `completed` referral is final.

---

## 7. Key flows

### 7.1 New screening (Flow A)

1. Health worker logs in.
2. `POST /encounters` with patient ID, age, sex, date. Returns encounter in `draft`.
3. Records or uploads 3–5 clips. Each clip: `POST /encounters/{id}/recordings` (multipart or pre-signed upload), then the server runs quality checks and returns pass/fail with reasons.
4. `PUT /encounters/{id}/symptoms` (repeatable).
5. `POST /encounters/{id}/submit` → status `submitted`, then `queued` or `processing`.
6. Frontend polls `GET /encounters/{id}` every 2 s (back off to 5 s after 20 s) until `complete` or `failed`. Progress copy per stage (`stage_timings_ms` drives the label).
7. Results screen shows category, confidence, factors, recommendation, disclaimer.
8. If recommended, `POST /encounters/{id}/referrals` with status `referred` and `test_type`.

### 7.2 Clinician review (Flow B)

1. Clinician filters `GET /encounters?site=…&risk_category=UNCERTAIN` (or `confidence_band=LOW`).
2. Opens detail: factors, audio playback (pre-signed URL, 5-minute expiry, logged), symptom answers.
3. `POST /encounters/{id}/reviews` with `CONFIRM` or `OVERRIDE` (note required on override).
4. Override writes a new `referrals` row if the new recommendation is `REFER_CONFIRMATORY`.

### 7.3 Admin monitoring (Flow C)

1. `GET /dashboard?site=…&from=…&to=…` returns counts and rates (§9.3).
2. `GET /exports/aggregate.csv?…` streams a CSV with no patient IDs and no encounter IDs. Export writes an audit row.

### 7.4 Override rule

- Clinicians cannot edit a `result`. They record a `review` that supersedes the recommendation in views.
- The UI shows both the model recommendation and the clinician decision.

---

## 8. ML pipeline contract

### 8.1 Prediction request (backend → ML service)

`POST /v1/predict` (internal network only, mTLS or shared service token)

```json
{
  "request_id": "uuid",
  "encounter_id": "uuid",
  "model_version": "1.0.0",
  "recordings": [
    { "recording_id": "uuid", "object_url": "pre-signed-url", "sha256": "..." }
  ],
  "symptoms": {
    "schema_version": "2026.1",
    "answers": { "cough_duration_weeks": 6, "fever": true, "fever_duration_days": 10, "night_sweats": null }
  }
}
```

Rules:
- The ML service fetches audio from the pre-signed URL, verifies `sha256`, and rejects on mismatch.
- Only recordings with `quality.passed = true` are sent.
- `model_version` must match the active version, or the request is rejected with `409` so the backend re-queues.

### 8.2 Prediction response (ML service → backend)

```json
{
  "request_id": "uuid",
  "model_version": "1.0.0",
  "artifact_hash": "sha256:…",
  "risk_probability": 0.71,
  "audio": { "probability": 0.68, "segments_used": 11 },
  "symptoms": { "probability": 0.74 },
  "confidence_band": "HIGH",
  "confidence_reasons": [],
  "factors": [ { "...": "as §5.5" } ],
  "stage_timings_ms": { "fetch": 820, "denoise": 340, "segment": 210, "features": 900, "audio_model": 120, "symptom_model": 5, "fusion": 3, "uncertainty": 2 }
}
```

The backend maps `risk_probability` to category and recommendation using §5.6 with the thresholds from the active model version. The ML service does not decide the category; that keeps the rules in one place and auditable.

Error codes:

| HTTP | Meaning | Backend action |
|---|---|---|
| 200 | Result | Store result, move to `complete` |
| 409 | Model version mismatch | Re-queue |
| 422 | Input invalid (e.g. hash mismatch, no usable audio) | Mark `failed`, notify clinician |
| 503 | Unavailable | Keep `queued`, backoff |
| 500 | Internal | Retry up to 5 times, then `failed` |

### 8.3 Pipeline stages

1. **Fetch and verify** (hash check, WAV decode)
2. **Denoise** (spectral gating; parameters in model config)
3. **Segment** (energy + spectral cues; returns cough events with start/end)
4. **Features** — per segment: MFCC (13 coefficients + Δ + ΔΔ), log-Mel (64 bands). Pooled per encounter (mean, std, max over segments)
5. **Audio model** — baseline logistic regression on pooled features; upgrade path: 1D CNN on log-Mel segments, then pretrained embeddings (PRD §10)
6. **Symptom model** — encode per §5.3 (null → unknown token), then logistic regression
7. **Fusion** — late fusion: weighted average of branch probabilities (weights in config). Feature-level fusion is a later option
8. **Uncertainty** — §5.7
9. **Factors** — §5.5. Logistic regression: signed contribution = coefficient × standardized value. CNN (later): per-segment score and saliency, with the method documented

Stage budget (NFR-1, target total < 15 s including network): fetch ≤ 3 s, denoise + segment + features ≤ 5 s, models + fusion ≤ 1 s.

### 8.4 Model evaluation contract

Every candidate model must produce, before activation:

| Metric | Split | Required |
|---|---|---|
| Sensitivity | held-out, external | yes |
| Specificity | held-out, external | yes |
| AUROC | held-out, external | yes |
| False-negative rate (1 − sensitivity) | held-out, external | yes |
| Brier score + calibration plot | held-out | yes |
| Per-site / per-device breakdown | external | yes where data allows |
| Missed-case proportion vs cough-only and symptom-only | held-out | yes (PRD §13) |

Activation rules:
- Sensitivity at the chosen threshold meets the target in config (`targets.sensitivity_min`, value to be set with the supervisor).
- Patient-level split check passes (no patient in two splits).
- Metrics stored in `model_versions.metrics`.
- Only one version is `active`. Switching versions is an admin action and writes an audit row.

---

## 9. API

Base path: `/api/v1`. JSON unless noted. Auth: `Authorization: Bearer <access_token>`. Errors use RFC 7807 problem JSON.

### 9.1 Endpoints

**Auth**

| Method | Path | Role | Purpose |
|---|---|---|---|
| POST | `/auth/login` | public | Email + password → access token (15 min) + refresh token (8 h, httpOnly cookie) |
| POST | `/auth/refresh` | any | Rotate refresh token |
| POST | `/auth/logout` | any | Revoke refresh token |
| GET | `/me` | any | Current user, role, site |

**Users (admin)**

| Method | Path | Purpose |
|---|---|---|
| GET | `/users` | List users in site |
| POST | `/users` | Create user, assign role |
| PATCH | `/users/{id}` | Change role, activate/deactivate |

**Encounters**

| Method | Path | Role | Purpose |
|---|---|---|---|
| POST | `/encounters` | health_worker, admin | Create draft |
| GET | `/encounters` | all (scoped) | List with filters: `from`, `to`, `risk_category`, `confidence_band`, `referral_status`, `status`; cursor pagination |
| GET | `/encounters/{id}` | all (scoped) | Detail: encounter, recordings (metadata), symptoms, latest result, referral, latest review |
| PATCH | `/encounters/{id}` | health_worker (draft only) | Edit demographics |
| DELETE | `/encounters/{id}` | admin | Soft delete |

**Recordings**

| Method | Path | Role | Purpose |
|---|---|---|---|
| POST | `/encounters/{id}/recordings` | health_worker | Upload (multipart). Returns recording with quality result |
| POST | `/encounters/{id}/recordings/upload-url` | health_worker | Pre-signed PUT URL for direct upload, then `complete` call |
| GET | `/recordings/{id}/audio` | health_worker (own), clinician (site) | Returns 302 to a 5-minute pre-signed GET. Logged |
| DELETE | `/recordings/{id}` | health_worker (draft only) | Remove before submit |

**Symptoms**

| Method | Path | Role | Purpose |
|---|---|---|---|
| GET | `/encounters/{id}/symptoms` | scoped | Answers + schema |
| PUT | `/encounters/{id}/symptoms` | health_worker (draft only) | Partial save |

**Submission and results**

| Method | Path | Role | Purpose |
|---|---|---|---|
| POST | `/encounters/{id}/submit` | health_worker | Validates §5.1 and §5.3, moves to `submitted` |
| GET | `/encounters/{id}/result` | scoped | Latest result with disclaimer |
| GET | `/encounters/{id}/results` | scoped | All results (history) |

**Referrals and reviews**

| Method | Path | Role | Purpose |
|---|---|---|---|
| POST | `/encounters/{id}/referrals` | health_worker, clinician | Create or update referral (`referred`, `declined`, `completed`) |
| POST | `/encounters/{id}/reviews` | clinician | `CONFIRM` or `OVERRIDE` with note |

**Dashboard and exports**

| Method | Path | Role | Purpose |
|---|---|---|---|
| GET | `/dashboard` | admin (site), researcher (all) | Aggregates §9.3 |
| GET | `/exports/aggregate.csv` | admin, researcher | Aggregate CSV, audited |

**Model admin**

| Method | Path | Role | Purpose |
|---|---|---|---|
| GET | `/models` | admin, researcher | Versions, status, metrics |
| POST | `/models/{id}/activate` | admin | Set active version (audited) |

### 9.2 Audit actions

`login.success`, `login.failure`, `user.create`, `user.update`, `encounter.create`, `encounter.submit`, `recording.upload`, `recording.play`, `result.create`, `referral.create`, `referral.update`, `review.create`, `export.create`, `model.activate`, `encounter.delete`.

Every entry carries `model_version_id` where a risk output is involved.

### 9.3 Dashboard metrics

Per site and period:
- Encounters created, submitted, completed, failed
- Risk category counts
- Flagged-uncertain rate = `UNCERTAIN` ÷ `complete`
- Referral rate = `referred` ÷ `complete`
- Referral completion rate = `completed` ÷ `referred`
- Median and p95 end-to-end time (submission to `complete`)
- Active health-worker count

Researcher view adds sensitivity, specificity, and false-negative rate where outcome labels exist (`model_versions.metrics` for held-out; outcome-linked records once available).

### 9.4 Pagination and filters

- Cursor pagination: `?limit=` (max 100) and `?cursor=`.
- Sort: `encounter_date DESC, id DESC`.
- Filters are AND-combined. Unknown filter keys return `400`.

### 9.5 Rate limits

- `POST /auth/login`: 5 per minute per IP and per account.
- Upload endpoints: 30 per minute per user.
- All others: 300 per minute per user.

---

## 10. Frontend

### 10.1 Screens

| # | Screen | Route | Roles |
|---|---|---|---|
| 1 | Login | `/login` | public |
| 2 | Encounter list | `/encounters` | all (scoped) |
| 3 | New encounter (patient info) | `/encounters/new` | health_worker, admin |
| 4 | Audio capture | `/encounters/:id/audio` | health_worker |
| 5 | Symptom questionnaire | `/encounters/:id/symptoms` | health_worker |
| 6 | Processing | `/encounters/:id/processing` | health_worker |
| 7 | Results | `/encounters/:id/result` | scoped |
| 8 | Encounter detail / review | `/encounters/:id` | scoped |
| 9 | Admin dashboard | `/dashboard` | admin, researcher |
| 10 | Users (admin) | `/admin/users` | admin |
| 11 | Models (admin/researcher) | `/admin/models` | admin, researcher |

Screens 2 and 8 are the case history and clinician detail views from PRD §12.

### 10.2 Audio capture behaviour

- Request microphone permission. If denied, show upload only, with a plain-language explanation.
- Record up to 10 s per clip; show a live level meter.
- After each clip, show the quality result. Passed clips show a tick; failed clips show the reason in plain words and a "Record again" button.
- Upload fallback accepts WAV and MP3 ≤ 10 MB.
- Stop recording automatically at 5 clips.

### 10.3 Results screen content (order fixed)

1. Disclaimer banner
2. Risk category with colour and text label (never colour alone)
3. Confidence band. `LOW` shows an "Uncertain — please review" label with a distinct border and icon (FR-16)
4. Contributing factors (top 5, plain language)
5. Recommendation and referral action
6. Model version (small text)

### 10.4 Accessibility and low-bandwidth

- WCAG 2.1 AA contrast. Targets ≥ 44 px. Font ≥ 16 px.
- Each step is one task per screen. No multi-column forms on phones.
- Static assets < 300 KB gzipped for first load. Offline reading of drafts is not required for MVP; the app degrades to a clear "connection needed" message.
- Language: English for MVP. All strings in one file to allow translation later.

---

## 11. Non-functional specification

| Area | Requirement | Verification |
|---|---|---|
| Performance | p95 submission-to-result < 15 s on a 2 Mbps connection (NFR-1) | Load test with recorded timings from `stage_timings_ms` |
| Availability | 99% monthly uptime for API (NFR-3) | Uptime monitor |
| Degradation | ML down → encounters queued; no data loss; user notified | Chaos test: stop ML service during submit |
| Scalability | Stateless API; ML service horizontally scalable; queue-backed | Two-site concurrent load test |
| Security | TLS 1.2+, encryption at rest, role checks server-side, argon2id, no PHI in logs | Automated tests + dependency scan in CI |
| Privacy | Pseudonymous IDs, minimal fields, pre-signed audio URLs (5 min), retention job | Tests + privacy review checklist in `docs/` |
| Auditability | Every risk output, referral, review, audio play, export, login recorded | Test that each action writes one audit row |
| Explainability | Every result has ≥ 1 factor and the disclaimer | Schema validation test on responses |
| Accessibility | WCAG 2.1 AA on the key screens | axe scan in CI + manual check |
| Maintainability | Thresholds, schemas, and labels in config; no magic numbers in code | Lint rule + review |

---

## 12. Configuration

Single config per environment, loaded at startup, validated against a schema.

| Key | Owner | Example / default |
|---|---|---|
| `auth.access_ttl_min` | backend | 15 |
| `auth.refresh_ttl_h` | backend | 8 |
| `auth.lockout.attempts` / `.minutes` | backend | 5 / 15 |
| `storage.audio_max_mb` | backend | 10 |
| `storage.presign_ttl_s` | backend | 300 |
| `recording.min_count` / `max_count` | backend | 3 / 5 (submit minimum / capture maximum) |
| `recording.max_clip_s` | frontend | 10 |
| `quality.*` | ML | §5.1 values |
| `symptoms.schema_version` | backend | `2026.1` |
| `symptoms.fields` | backend | §5.3 |
| `sites.*.patient_id_regex` | backend | per site |
| `retention.audio_days` / `encounter_years` | backend | per `docs/data.md` |
| `ml.timeout_s` | backend | 30 |
| `ml.retry.max` | backend | 5 |
| `ml.retry.base_s` | backend | 1 |
| `targets.sensitivity_min` | ML | set with supervisor |
| `thresholds.t_high` / `t_elevated` | ML (in model config) | set on validation set |
| `confidence.delta` / `epsilon` | ML (in model config) | set on validation set |
| `fusion.weights` | ML (in model config) | set on validation set |

---

## 13. Error handling and logging

- Every error response uses problem JSON with `type`, `title`, `status`, `detail`, and `request_id`.
- Logs are structured JSON. Fields: `ts`, `level`, `request_id`, `actor_id`, `route`, `status`, `latency_ms`. No audio content, symptom values, or patient IDs.
- Background jobs (queue retry, retention purge) log start, counts, and errors. Each purge writes an audit row with the number of objects removed.
- Unhandled exceptions return a generic 500 with `request_id`. Details go to the server log only.

---

## 14. Testing strategy

| Layer | Tools | Scope |
|---|---|---|
| Unit | pytest, Vitest | Quality checks, symptom encoding, threshold mapping, confidence logic, factor ordering |
| API | pytest + httpx | Each endpoint × role matrix; validation errors; state transitions |
| Pipeline | pytest with fixture WAVs | Denoise, segmentation, feature shapes, determinism (same input → same output) |
| Model | scripts in `ml/evaluation/` | Metrics in §8.4; patient-split check; threshold reproduction |
| Integration | Docker Compose | Full flow: login → encounter → audio → symptoms → submit → result → referral → audit rows |
| E2E | Playwright | Flows A, B, C on desktop and a 390 px mobile viewport |
| Accessibility | axe-core in Playwright | Key screens |
| Performance | k6 | Submit-to-result p95 with simulated ML latency |
| Resilience | scripted | ML service stopped during submit → queued → recovers |

Definition of done for a feature: unit and API tests pass, audit rows verified for any action it adds, disclaimer present on any risk output, and the matching PLAN.md item checked off.

---

## 15. Deployment (indicative)

- Containers: `frontend` (static build served by nginx), `backend`, `ml`, `postgres`, `minio` (dev only; production uses a managed S3-compatible service).
- Environments: `dev` (Docker Compose), `staging`, `pilot`. Production hosting and data residency pending (PRD §16).
- Secrets via environment or secret manager; never in the repo.
- Database migrations run as a separate step before deploy (Alembic).
- The audit-log role and the append-only trigger are created in the first migration.

---

## 16. Open items

| # | Item | Blocks |
|---|---|---|
| 1 | Confirm tech stack (CLAUDE.md) | Scaffolding |
| 2 | Sensitivity target for threshold tuning | Model activation |
| 3 | Final symptom field set per site | §5.3 schema v2026.1 |
| 4 | Hosting and data residency | §15 |
| 5 | Retention periods | §4.3 |
| 6 | Dataset licence and access (e.g. CODA TB DREAM) | ML training |
| 7 | Ethics and regulatory approval before pilot with real patients | Pilot |
| 8 | Staff-facing factor labels reviewed by supervisor | §5.5 |
| 9 | Manual vs system integration for confirmatory tests | §4 `referrals` (MVP assumes manual) |

---

## 17. Revision history

| Version | Date | Change |
|---|---|---|
| 0.1 | 2026-12-20 | Initial draft derived from PRD |
| 0.2 | 2026-12-20 | Build-driven additions. `model_versions.is_placeholder`; `encounters`: `submitted_at`, `latest_result_id`, `attempts`, `next_attempt_at`, `last_error`; `recordings.quality_status`; `sites.patient_id_pattern`; new `refresh_tokens` table. Deviations (base64 audio to ML, `/auth/me`, 404 for out-of-scope, and others) are listed in `docs/decisions.md`. |
