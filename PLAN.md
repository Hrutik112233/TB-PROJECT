# Implementation Plan — TB Screening Web App

Derived from `TB Screening Web App — PRD.pdf`. Requirement IDs (FR-x, NFR-x) refer to that document. Rules for coding and handling data are in `CLAUDE.md`.

## 0. Guiding principles

1. **Screening support only.** No diagnostic claims in the UI, docs, or exports.
2. **Missed cases matter most.** Every model evaluation reports false-negative rate alongside sensitivity, specificity, and AUROC.
3. **Explainable and auditable by default.** A result without contributing factors or an audit record is not complete.
4. **Build the vertical slice first.** One end-to-end encounter (login → audio → symptoms → result → history) before extra screens.

## 1. Phase 0 — Setup and decisions (week 1)

| Task | Output | Done when |
|---|---|---|
| Confirm stack (see CLAUDE.md) | Updated CLAUDE.md | Stack agreed with supervisor |
| Scaffold repo layout | `frontend/`, `backend/`, `ml/`, `infra/`, `docs/` | Each folder builds or runs its placeholder |
| Docker Compose | Postgres, MinIO, backend, ML, frontend | `docker compose up` starts all services |
| CI basics | Lint + test on push | Pipeline green on empty tests |
| Data access | Dataset licence and access documented in `docs/data.md` | Access request sent; status recorded |
| Decisions log | `docs/decisions.md` | Open items from PRD §16 recorded with assumptions |

**Risk:** Dataset access may take longer than the MVP timeline. Mitigation: build the pipeline against a public or synthetic dataset first and swap in the real data later.

## 2. Phase 1 — MVP (PRD §15 Phase 1)

### 2.1 Authentication and roles (FR-1, FR-2)

- Email/password login, argon2 hashing, JWT access tokens.
- Four roles: Health Worker, Clinician, Admin, Researcher.
- Admin endpoints: create user, deactivate user, assign role.
- Server-side role checks on every endpoint. Tests for each role × endpoint.

### 2.2 Patient encounter (FR-3, FR-4)

- Create encounter: pseudonymous patient ID, age, sex, site, date/time, health-worker ID.
- Reject free-text name fields. Validate ID format against site config.
- Store encounter metadata in Postgres.

### 2.3 Cough audio capture (FR-5, FR-6, FR-7)

- In-browser recording via `MediaRecorder` (3–5 coughs, each followed by a silence buffer).
- File upload for WAV and MP3. Convert to 16 kHz+ WAV server-side.
- Quality checks before submit: minimum duration, silence ratio, clipping, excessive noise. Show clear re-record prompts.
- Store audio in object storage, linked to encounter ID. Access via short-lived pre-signed URLs only.

### 2.4 Symptom questionnaire (FR-8, FR-9)

- Fields: cough duration, fever (y/n + duration), night sweats, weight loss, chest pain, fatigue, plus site-specific fields from config.
- Partial save and resume. Save drafts to the backend, not only browser storage.
- Field list lives in config so sites can extend it without code changes.

### 2.5 Audio pipeline (FR-10)

Build in `ml/audio/`:

1. Resample to 16 kHz, normalize amplitude.
2. Noise reduction (spectral gating or equivalent; parameters in config).
3. Cough segmentation (energy- and spectral-based; returns segment boundaries).
4. Features per segment: MFCCs and log-Mel spectrograms, fixed-length pooling per encounter.

Tests: fixture WAVs for silence, noise, clipping, and clean cough samples. Segmentation output checked against hand-labelled examples.

### 2.6 Symptom pipeline (FR-11)

Build in `ml/symptoms/`:

- Clean: normalize yes/no, parse durations, handle missing values with explicit "unknown" tokens (not silent imputation).
- Encode: one-hot for categoricals, numeric scaling for durations and age.
- Output: fixed-order feature vector with a schema version.

Tests: missing fields, out-of-range values, schema stability.

### 2.7 Baseline fusion model (FR-12, §10)

- **Baseline A:** Logistic regression on audio features (per-encounter pooled).
- **Baseline B:** 1D CNN on Mel-spectrogram segments.
- **Fusion:** Start with late (decision-level) fusion: average or stack the audio and symptom model probabilities. Feature-level fusion is a stretch goal.
- Threshold chosen on the validation set to meet a sensitivity target, not to maximize accuracy. Target value set with the supervisor and recorded in config.
- Training uses patient-level splits. Seeds fixed and recorded.

### 2.8 Uncertainty and referral logic (FR-14, FR-16, NFR-7)

- Confidence from the model's probability distance from the decision threshold, plus agreement between audio and symptom branches. Method documented in `docs/decisions.md`.
- Risk categories: Low / Elevated / High-risk / Uncertain. Boundaries in config.
- Each result includes the top contributing factors (for logistic regression: signed feature contributions; for the CNN: a simpler, documented method such as saliency or per-segment score, with its limits stated).
- Recommendation: "no referral" or "refer for confirmatory testing". Uncertain cases always recommend review.

### 2.9 Processing and results (FR-13, NFR-1)

- Submit triggers the ML service. Frontend polls or streams status and shows progress.
- Target: under 15 s end-to-end (NFR-1). Measure and log stage timings.
- If the ML service is down, store the encounter as "queued", notify the user, and retry in the background (NFR-3).
- Results screen: risk category, confidence, contributing factors, recommendation, "screening support, not diagnosis" banner, referral action.

### 2.10 Referral logging (FR-15)

- "Mark as referred" with a confirmatory test type: sputum smear, GeneXpert, chest X-ray, other.
- Manual logging for MVP (PRD §16 assumption).

### 2.11 Case history (FR-17)

- List of the current user's encounters, newest first.
- Filters: date range, risk level, referral status.
- Paginated API.

### 2.12 Audit logging (NFR-6, NFR-2)

- Append-only audit table: actor, action, object ID, timestamp, model version where relevant.
- Log: risk outputs, referral actions, audio and record access, role changes, logins.
- Test that writes happen and that no update or delete path exists.

### 2.13 Security baseline (NFR-2)

- TLS for all external traffic. Internal service-to-service auth.
- Encryption at rest for Postgres and object storage.
- Rate limiting on login.
- Dependency scan in CI.

**MVP exit criteria:**
- One encounter runs end-to-end: login → encounter → audio → symptoms → result → referral → history.
- Audit records exist for every output and referral.
- Baseline model report exists: sensitivity, specificity, AUROC, false-negative rate, patient-level split confirmed.
- Screening-support disclaimer on all result views.

## 3. Phase 2 — Uncertainty refinement and clinician workflow (PRD §15 Phase 2)

| Item | Requirement | Notes |
|---|---|---|
| Uncertainty refinement | FR-16, §10 | Calibrate probabilities (e.g. Platt or isotonic); report calibration curve |
| Clinician review screen | Flow B, §12 #8 | Filter Flagged/Uncertain; open case; confirm or override referral; add note |
| Override audit | NFR-6 | Overrides store original recommendation, new decision, reason, and clinician ID |
| Admin dashboard | FR-18, Flow C | Encounters per site/period, referral rate, flagged-uncertain rate |
| Aggregate export | Flow C step 2 | CSV export with no patient IDs; export is logged |
| Case-history filters | FR-17 | Add clinician-side filters |

**Exit criteria:** Clinician can review and override; admin dashboard matches database totals in tests; export contains no identifiers.

## 4. Phase 3 — External validation and model upgrade (PRD §15 Phase 3)

| Item | Requirement | Notes |
|---|---|---|
| External validation | §10, §14 | Evaluate on data from another site or device; report gap vs internal results |
| Pretrained audio model | §10 | Try HeAR, wav2vec2.0, or ResNet50 embeddings; compare to baseline on same splits |
| Performance monitoring | FR-19 | Per-site and per-model-version metrics where outcome labels exist |
| Model registry view | FR-19 | Researcher/admin sees the model version in use and its metrics |
| Drift check | §14 | Compare input feature distributions per site over time |

**Exit criteria:** External-validation report published in `docs/`. Model upgrade adopted only if it beats baseline on false-negative rate without unacceptable specificity loss.

## 5. ML evaluation plan (cross-phase)

**Metrics (reported every time):**
- Sensitivity, specificity, AUROC
- False-negative rate (TB-positive cases scored negative)
- Calibration (Brier score, calibration plot)
- Subgroup breakdown by site, device, and sex where data allows

**Splits:**
- Patient-level train / validation / test
- Automated check that no patient appears in more than one split
- Separate external test set once available

**Threshold:**
- Chosen on validation to meet the sensitivity target from config
- Specificity reported at that threshold, with the false-positive burden stated explicitly

**Missed-case analysis (PRD §13):**
- For each TB-positive case flagged by the multimodal model, record whether a cough-only or symptom-only model would have missed it.
- Report the proportion.

**Reproducibility:**
- Seeds, data version, config, and code commit hash stored with each model artifact.

## 6. Non-functional checkpoints

| NFR | Check | When |
|---|---|---|
| NFR-1 Performance | End-to-end timing under 15 s on a realistic connection | End of Phase 1 |
| NFR-2 Security | Encryption, role tests, audit tests, dependency scan | Every phase |
| NFR-3 Reliability | ML-service-down test: encounter queued, no data loss | End of Phase 1 |
| NFR-4 Scalability | Load test with concurrent encounters across two simulated sites | Phase 2 |
| NFR-5 Accessibility | Mobile viewport test; low-bandwidth throttling test; plain-language review | Phase 1 and 2 |
| NFR-6 Auditability | Audit completeness test | Every phase |
| NFR-7 Explainability | Every result has contributing factors (automated test) | Every phase |

## 7. Milestone summary

| Phase | Scope | Gate |
|---|---|---|
| 0 | Setup, decisions, data access | Repo runs in Docker; data access status known |
| 1 | MVP: capture, pipelines, baseline model, results, history, audit | MVP exit criteria in §2 met |
| 2 | Clinician review, admin dashboard, calibration | Phase 2 exit criteria in §3 met |
| 3 | External validation, model upgrade, monitoring | Validation report written; upgrade decision recorded |

## 8. Open items to resolve with the supervisor

1. Tech stack confirmation (proposed in CLAUDE.md).
2. Target sensitivity value for threshold tuning.
3. Confirmatory-test integration: manual logging for MVP (assumed).
4. Hosting and data-residency rules.
5. Site-specific symptom fields beyond the CODA TB DREAM-style baseline.
6. Dataset access and licence for training and external validation.
7. Ethics and regulatory approval needed before any pilot with real patients.

## 9. Risks

| Risk | Mitigation |
|---|---|
| Low specificity → high referral burden | Threshold tuning, "uncertain" category, clinician override, report false-positive burden |
| Performance drop across sites and devices | Phased external validation; per-site monitoring |
| Field audio quality varies | In-app quality checks; re-record prompts; quality flag in results |
| Health data privacy breach | Encryption, role checks, pseudonymous IDs, audit logs, minimal retention |
| Users treat result as a diagnosis | "Screening support" banner; no diagnostic wording; training note for users |
| Dataset access delayed | Develop on public or synthetic data; swap later |
| Scope creep into out-of-scope items | Out-of-scope list in CLAUDE.md; log requests in `docs/decisions.md` |
