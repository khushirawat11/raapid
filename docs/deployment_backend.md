# Backend deployment on Render

**Status: configured and locally simulated, NOT deployed.** Deploying needs your Render account and approval.

## What is configured
| Item | Where | Notes |
|---|---|---|
| Blueprint | `render.yaml` (repo root) | One free web service, `rootDir: backend`, `autoDeploy: false` |
| Build | `pip install -r requirements.txt && python -m app.warmup` | Warm-up validates config and downloads the ONNX embedding model at **build** time |
| Start | `uvicorn app.main:app --host 0.0.0.0 --port $PORT --workers 1 --proxy-headers --forwarded-allow-ips='*'` | One worker on purpose (in-process vector store, SQLite, in-process rate limiter) |
| Liveness / readiness | `GET /api/health`, `GET /api/ready` | Render health check uses `/api/health` |
| Python | `PYTHON_VERSION=3.12.8`, `backend/.python-version` | The anthropic SDK requires Python ≥ 3.10 |
| Runtime deps only | `backend/requirements.txt` | Test tools live in `requirements-dev.txt` |
| Memory | Measured on macOS, 2026-11-29: mock LLM, after warm-up and four API calls, maximum resident set size **326 MB and 405 MB** in two runs (`/usr/bin/time -l`). Not measured on Render. | The 512 MB free-plan fit is **unverified**. The earlier "261 MB" figure was not reproduced. |

## Security controls (enforced in code, `Settings.validate()`; the app refuses to start otherwise)
- **CORS:** `APP_ENV=production` requires explicit `https://` origins in `ALLOWED_ORIGINS`. `*` and `http://` are
  rejected. The optional `ALLOWED_ORIGIN_REGEX` (for Vercel preview URLs) must be anchored `^https://…$` and may not
  contain `.*`. Credentials (cookies) are disabled.
- **No public live LLM by accident:** any non-mock `LLM_PROVIDER` (gemini or anthropic) in production refuses to start
  unless `ALLOW_PUBLIC_LIVE_LLM=true`. The API has no authentication, so a live key would let anyone spend your quota.
  And on the Gemini free tier, Google may use the content to improve its products. The public demo runs the labelled
  mock, and Gemini is for local evaluation.
- **Rate limiting (required in production):** per-IP sliding window on POSTs. The defaults are analyze 30/min,
  evaluation 4/min, other 60/min. It returns structured 429s with `Retry-After`.
- **Authentication: none.** The API has no sign-in, API keys or sessions. Anyone who can reach the public URL can call every
  endpoint. That includes the review endpoints, which record simulated approve or reject decisions in the database, and the
  evaluation run endpoint. Rate limits slow abuse but do not stop it. CORS restricts which browser origins may call the API.
  It does not authenticate callers, and it does not stop requests made outside a browser. The public deployment is therefore
  limited to synthetic data, the mock LLM and the demonstration review actions. Do not connect it to real patient data or
  payer systems until authentication and access control exist (see `productionization.md`).
- **Uploads: off in production.** `UPLOADS_ENABLED=true` is refused at startup. Upload and delete return 403
  `UPLOADS_DISABLED`.
- **Fault injection: off in production.** `render.yaml` sets `ENABLE_FAULT_INJECTION=false`. Startup refuses
  `ENABLE_FAULT_INJECTION=true` when `APP_ENV=production` (checked 2026-11-29). It stays available for the local demo, where
  it is on by default.
- **Secrets:** only in Render environment variables (`sync: false`). Never in the repo or in `VITE_*` variables.
  Config errors never echo values.
- **Logging:** JSON to stdout, which Render collects. Free text is redacted structurally (`core/logging.py`), and logs
  carry request ids, enums and counts, never queries or quotes.
- **Data:** synthetic only. Do not point this deployment at real PHI (see `productionization.md`).

## Persistence (read this)
`DB_PATH=/tmp/clinsure.db` is **ephemeral** on the free plan: cases, reviewer decisions and evaluation runs reset on
every restart or redeploy, and free instances sleep after inactivity. The corpus and index rebuild from the repo at
startup, so nothing essential is lost. For durable data:
1. **Short term:** a Render persistent disk (paid plan) mounted at, say, `/var/data`, with `DB_PATH=/var/data/clinsure.db`.
2. **Production:** Postgres. `storage/db.py` is the only persistence module. Its four tables (`cases`, `decisions`,
   `audit`, `evals`) map directly. Swap the sqlite3 calls for SQLAlchemy/psycopg, manage the schema with Alembic, store
   `result_json` as JSONB, and run more than one worker once the rate limiter moves to Redis.

## Deploy (after you approve)
1. Push the repo to GitHub (private is fine; Render needs access to the repo).
2. Render dashboard → **New → Blueprint** → select the repo. Render reads `render.yaml`.
3. Set the `sync: false` variables:
   - `ALLOWED_ORIGINS` = your Vercel production URL, e.g. `https://clinsure-ai.vercel.app`. Set it after the frontend
     exists. Until then use a placeholder `https://` origin so startup validation passes.
   - `ALLOWED_ORIGIN_REGEX` (optional), for preview URLs.
   - Leave `GEMINI_API_KEY` **empty** (`LLM_PROVIDER=mock`).
4. **Manual Deploy.** Watch the build log for `warm-up ok`.
5. Verify (replace the host):
   ```bash
   API=https://clinsure-ai-api.onrender.com
   curl -s $API/api/health ; curl -s $API/api/ready
   curl -s -X POST $API/api/cases/analyze -H 'Content-Type: application/json' \
        -d '{"query":"Is heart failure an active condition for this patient?","patient_id":"P-1001"}' | head -c 300
   # CORS: allowed origin gets the header, others don't
   curl -s -o /dev/null -D - -X OPTIONS $API/api/cases/analyze -H "Origin: https://clinsure-ai.vercel.app" \
        -H "Access-Control-Request-Method: POST" | grep -i access-control-allow-origin
   curl -s -o /dev/null -D - -X OPTIONS $API/api/cases/analyze -H "Origin: https://evil.example" \
        -H "Access-Control-Request-Method: POST" | grep -ci access-control-allow-origin   # expect 0
   .venv/bin/python scripts/smoke_api.py $API --origin https://clinsure-ai.vercel.app
   ```

## Local production simulation (what was actually run)
```bash
cd backend
APP_ENV=production ALLOWED_ORIGINS=https://clinsure-ai.vercel.app TRUST_PROXY=true ../.venv/bin/python -m app.warmup   # ok
APP_ENV=production ALLOWED_ORIGINS='*' ../.venv/bin/python -m app.warmup   # ConfigError: rejected '*'
```
