# Decisions and assumptions (build v0.1)

Each entry records a choice made while building the first version, where the PRD or SPEC
left the answer open. Revisit these with the supervisor before any pilot.

## Stack and environment
- **SQLite for development and tests, Postgres for production.** Docker is not available on the build machine, so the test suite runs on SQLite. The Postgres-only append-only trigger is in `infra/postgres/audit_append_only.sql`. It has not been applied or tested against a live Postgres.
- **Local filesystem object storage.** The `LocalObjectStore` interface is shaped so an S3-compatible backend can replace it. Swap before pilot.
- **Schema created with `create_all` at startup.** Alembic migrations are still to be added (SPEC §15).

## ML service
- **Development placeholder model (`ml/models/dev-placeholder`).** Its coefficients are hand-set, not trained. It is flagged `is_placeholder`, and the UI shows a warning banner on every result. It exists only to exercise the pipeline end to end.
- **Audio branch absent in the placeholder, so every result is LOW confidence.** The uncertainty rules (SPEC §5.7) add `audio_branch_absent` as a reason. This is my decision, not in the SPEC: without an audio model the system must not claim a category, so it reports UNCERTAIN and routes the case to review.
- **Silence threshold −55 dBFS, maximum silent-frame ratio 0.95.** Coughs are sparse, so a normal clip is mostly background. A tighter silence rule rejected valid clips in testing. These are placeholders to tune on field recordings.
- **Denoising is spectral gating and segmentation is energy-based.** SPEC §8.3 also mentions spectral cues for segmentation; these are not implemented yet.
- **Audio features are MFCC mean and std plus log-Mel mean per segment.** Segments are pooled across all usable recordings using mean and std.
- **Training script (`ml/training/train.py`) refuses to run if a patient appears in more than one split** (SPEC §8.4). It has only been tested on synthetic data.

## Backend
- **Risk category mapping lives in the backend, not the ML service** (SPEC §8.2). Thresholds are read from the model version's stored config.
- **Audio is sent to the ML service as base64 in the JSON body.** SPEC §8.1 describes pre-signed URLs. That needs a storage-aware fetch path; base64 is acceptable on the internal network at pilot scale.
- **Audio is served through the API with auth and an audit row,** not a pre-signed redirect (SPEC §4.1). The response is marked `no-store`.
- **One referral per encounter** (`referrals.encounter_id` is unique). A new result updates the existing referral if it has not been referred yet.
- **Out-of-scope encounters return 404, not 403,** so the API does not confirm that an ID exists. Researchers get 404 on encounter detail for this reason.
- **Symptom PUT replaces the full answer set.** The client sends the whole questionnaire each time.
- **Submission can return an encounter to draft** when pending quality checks show fewer than three usable recordings, so the health worker can re-record (SPEC §5.1).
- **Activating a model version requires the ML service to have that exact artifact loaded.** Otherwise the database and the served model would disagree.
- **Worker is an in-process thread.** Fine for one API instance. Several instances need a real queue; SPEC §6.1 describes the behaviour, not the technology.
- **Auth endpoints are under `/api/v1/auth/*`,** including `/auth/me`. SPEC §9.1 lists `/me`.

## Not yet built (from SPEC)
- Rate limiting on login and uploads (SPEC §9.5). Account lockout is implemented.
- Pre-signed direct upload (`upload-url` endpoint, SPEC §9.1).
- Model-registry and audit-log pages in the UI. Both have API endpoints.
- Researcher sensitivity, specificity and false-negative dashboards. These need outcome labels the system does not collect yet.
- Hard-delete job for soft-deleted encounters.
- Alembic migrations, Docker Compose deployment, CI.
