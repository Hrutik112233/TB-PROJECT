# CLAUDE.md — TB Screening Web App

Guidance for Claude Code when working in this repository. Source of truth for requirements: `TB Screening Web App — PRD.pdf`. Implementation plan: `PLAN.md`.

## What this project is

A web application for health workers, clinicians, and program administrators that:
1. Captures 3–5 cough audio recordings and a symptom questionnaire per patient encounter.
2. Runs an audio pipeline (noise reduction, cough segmentation, MFCC / Mel-spectrogram features, 1D CNN or logistic-regression baseline) and a symptom pipeline (clean, encode, normalize).
3. Fuses both representations into one multimodal risk model.
4. Returns a risk category, confidence/uncertainty flag, contributing factors, and a referral recommendation.
5. Supports referral logging, case history, clinician review, and admin dashboards.

This is a **screening-support and referral tool. It is not a diagnostic device.** Every result screen and export must say so.

## Non-negotiable constraints

- **Explainability (NFR-7):** Never return a bare numeric score. Every result includes human-readable contributing factors.
- **Uncertainty (FR-16):** Low-confidence predictions are visually distinct from high-confidence ones. Do not hide them.
- **Missed-case focus:** Evaluate false negatives explicitly. Do not report accuracy or AUROC alone.
- **Privacy (FR-4, NFR-2):** Use pseudonymous patient IDs. Collect no identifiers beyond what the site protocol requires. Encrypt in transit (TLS) and at rest. Audio goes to access-controlled object storage, never to a public URL.
- **Audit logging (NFR-6):** Every risk-score output, referral action, and data access writes a timestamped audit record. Audit records are append-only.
- **Degradation (NFR-3):** If the ML service is down, queue the encounter and notify the user. Never block data capture.
- **Model versioning (FR-19, Section 9):** Every model output stores the model version used.
- **Patient-level splits (Section 10):** Never let the same patient appear in train and test. Do not split by recording.
- **Do not invent clinical logic.** Thresholds, risk categories, and referral rules come from the trained model and documented protocol. Put them in config, not hard-coded in UI code.

## Roles

| Role | Access |
|---|---|
| Health Worker | Create encounters, record audio, submit symptoms, view own cases, mark referrals |
| Clinician | All cases, filter by Flagged/Uncertain, add clinical notes, confirm or override referrals |
| Admin | Create/deactivate users, assign roles, site-level dashboards, export aggregate reports |
| Researcher | De-identified exports, model version and performance dashboards |

Enforce roles on the backend. Hiding UI elements is not access control.

## Architecture

```
Web Frontend (SPA) → Backend API (auth, encounters, storage, routing)
                        → ML Inference Service (audio pipeline + symptom pipeline → fusion → uncertainty logic)
                        → Data Store (Postgres: metadata, symptoms, outputs, audit log)
                        → Object Storage (audio files, pre-signed access only)
```

- Keep the ML inference service separate from the backend API. The backend routes requests; it does not run models.
- The ML service exposes a prediction endpoint and returns risk score, confidence, contributing factors, and model version.

## Planned stack (not fixed by the PRD — confirm before scaffolding)

- **Frontend:** React + TypeScript + Vite. Mobile-responsive, low-bandwidth friendly, plain language.
- **Backend API:** Python FastAPI. Postgres via SQLAlchemy + Alembic migrations.
- **ML service:** Python FastAPI. librosa / torchaudio for features, PyTorch for the CNN, scikit-learn for the logistic-regression baseline.
- **Storage:** Postgres for records. S3-compatible object storage (MinIO locally) for audio.
- **Auth:** Email + password (argon2 hashing), short-lived JWT access tokens, role claims checked server-side.
- **Local dev:** Docker Compose runs Postgres, MinIO, backend, ML service, and frontend.

If the stack changes, update this section first.

## Repository layout (planned)

```
frontend/      React SPA
backend/       FastAPI API, models, migrations, audit logging
ml/            Audio + symptom pipelines, training scripts, evaluation, model artifacts (not committed)
infra/         Docker Compose, deployment config
docs/          Data notes, evaluation reports, decisions
PLAN.md
CLAUDE.md
```

## Coding conventions

- Match the style of the surrounding code. Read neighboring files before writing new ones.
- Python: type hints on all public functions, `ruff` for lint and format, `pytest` for tests.
- TypeScript: strict mode on, no `any` without a comment explaining why.
- Keep feature-processing code deterministic. Fix random seeds in training and record them.
- Put all thresholds, feature parameters, and model paths in config files, not in code.
- Do not log audio contents, symptom values, or patient IDs in application logs. Log IDs only where unavoidable, and never names.
- Comment only where the reason is non-obvious (clinical rule, regulatory constraint, numerical choice).

## Testing requirements

- **Audio validation (FR-6):** Unit tests for silence detection, excessive-noise detection, and minimum duration, using fixture WAVs.
- **Symptom pipeline:** Tests for encoding, normalization, and handling of missing fields.
- **Fusion and uncertainty logic:** Tests that low-confidence outputs get flagged and that flagged outputs carry contributing factors.
- **Authorization:** Tests that each role can and cannot reach each endpoint.
- **Audit log:** Tests that risk outputs and referral actions write audit records.
- **ML evaluation:** Report sensitivity, specificity, AUROC, and false-negative rate on held-out and external data. Include a patient-level split check.

Do not mark a feature done until its tests pass. If a test cannot run here, say so.

## Data handling

- Raw audio and labelled datasets are never committed to git. Add them to `.gitignore`.
- Model artifacts are versioned by name and hash. Record the training data version and config next to each artifact.
- Retention: default to minimum necessary. Implement a deletion job driven by a configurable retention period. Do not hard-code it.
- Dataset origin and licence (e.g. CODA TB DREAM) must be documented in `docs/` before use.

## Open items (from PRD Section 16)

- Confirmatory-test integration: assume manual logging for MVP.
- Hosting and data-residency requirements: unresolved. Do not choose a cloud region or provider without confirmation.
- Symptom field set: CODA TB DREAM-style fields are the baseline. Keep the field list in config so sites can extend it.

## Out of scope (do not build yet)

- EHR / HL7 / FHIR integration
- Multi-language voice UI
- Native offline-first mobile app
- SMS or automated referral routing
- Multi-country deployment infrastructure

## Working with this repo

- Read `PLAN.md` before starting a phase. Work in phase order unless asked otherwise.
- When a requirement in the PRD is ambiguous, record the assumption in `docs/decisions.md` and say so in the summary.
- Never disable an audit, auth, or encryption check to make a test pass.
