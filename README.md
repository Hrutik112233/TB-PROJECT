# TB Screening Web App

Screening-support and referral tool for health workers, clinicians and programme administrators. It combines cough audio and a symptom questionnaire into a risk screen with an uncertainty flag. **It does not diagnose tuberculosis.**

Read first: [`CLAUDE.md`](CLAUDE.md) (rules for working in this repo), [`SPEC.md`](SPEC.md) (technical spec), [`PLAN.md`](PLAN.md) (phases), [`docs/decisions.md`](docs/decisions.md) (assumptions and gaps).

## Layout

| Folder | What it is |
|---|---|
| `ml/` | ML inference service (FastAPI): audio pipeline, symptom pipeline, fusion, uncertainty, training script |
| `backend/` | API (FastAPI + SQLAlchemy): auth, encounters, recordings, results, referrals, reviews, reports, audit |
| `frontend/` | Web app (React + TypeScript + Vite) |
| `infra/` | Database hardening SQL |
| `docs/` | Decisions and assumptions |

## Run it locally

Requires Python 3.13 and Node 22. Use three terminals.

**1. ML service** (`ml/`)

```powershell
cd ml
python -m venv .venv
.\.venv\Scripts\python -m pip install fastapi "uvicorn[standard]" "numpy<2.3" scipy soundfile scikit-learn joblib python-multipart httpx
.\.venv\Scripts\python -m uvicorn tbml.api:app --port 8001
```

**2. Backend API** (`backend/`)

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt pytest email-validator
$env:TB_BOOTSTRAP_PASSWORD = "choose-a-long-password"
.\.venv\Scripts\python -m app.cli create-site --code SITE-01 --name "Pilot site" --pattern "SITE-[0-9]{4}"
.\.venv\Scripts\python -m app.cli create-user --email admin@example.org --role admin --site SITE-01 --name "Site admin"
.\.venv\Scripts\python -m uvicorn "app.main:create_app" --factory --port 8000
```

**3. Frontend** (`frontend/`)

```powershell
cd frontend
npm install
npm run dev
```

Open http://localhost:5173 and log in with the account created above. Create health-worker and clinician accounts from the Users page.

## Tests

```powershell
cd ml;       .\.venv\Scripts\python -m pytest -q     # 37 tests: audio, symptoms, pipeline, API, metrics, training
cd backend;  .\.venv\Scripts\python -m pytest -q     # 61 tests: auth, role access, full flow, processing, admin
cd frontend; npm test                                # 17 tests: WAV encoding, labels, API errors, result view
cd frontend; npm run build                           # type-check and production bundle
```

## Configuration

Backend settings use the `TB_` prefix (see `backend/app/config.py`). Important ones for any deployment:

| Variable | Default | Note |
|---|---|---|
| `TB_JWT_SECRET` | dev placeholder | **Must be set** to a long random value outside development |
| `TB_DATABASE_URL` | SQLite file under `backend/data/` | Use Postgres in production |
| `TB_STORAGE_DIR` | `backend/data/objects` | Audio files. Keep off any public path |
| `TB_ML_BASE_URL` | `http://localhost:8001` | Internal network only |
| `TB_SECURE_COOKIES` | `false` | Set `true` behind HTTPS |

Pipeline thresholds and the symptom schema live in `ml/config/pipeline.json`. Do not hard-code them.

## Current state

- The **model is a development placeholder.** Every result is UNCERTAIN until a trained artifact is deployed. See `docs/decisions.md`.
- Single-process deployment: the processing worker runs inside the API process.
- Not yet built: Alembic migrations, rate limiting, Docker Compose, direct pre-signed uploads. The full list is in `docs/decisions.md`.
