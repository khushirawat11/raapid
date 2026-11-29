# Frontend deployment on Vercel

**Status: configured and verified locally, NOT deployed.** The Vercel CLI on this machine is logged in as
`<your-vercel-account>`. Nothing has been linked or deployed.

## Verified configuration
| Setting | Value | Where |
|---|---|---|
| Framework | Vite (React 18 + TypeScript) | `frontend/vercel.json` |
| Root directory | `frontend` | Vercel project setting (or run the CLI from `frontend/`) |
| Install / build / output | `npm install` / `npm run build` (typecheck, then build) / `dist` | `frontend/vercel.json` |
| Routing | Hash-based (`#/…`), so no SPA rewrites are needed | – |
| Security headers | `nosniff`, `Referrer-Policy`, `X-Frame-Options: DENY`, `Permissions-Policy` | `frontend/vercel.json` |
| API base URL | Every request goes through `buildApiUrl(VITE_API_BASE_URL, path)`, the only `fetch` call site | `src/services/api.ts` |

**Build guard (`vite.config.ts`).** When `VERCEL=1`, a production build **fails** if `VITE_API_BASE_URL` is empty,
not `https`, points at localhost, or ends in `/api`. This was verified locally with `REQUIRE_API_BASE_URL=1`:
- `http://localhost:8000` was rejected (exit 1).
- `…/api` was rejected.
- `https://…onrender.com` built, and the URL is baked into the bundle.

You can't ship a frontend that calls a dev server.

## Environment variables
| Name | Scope | Value | Secret? |
|---|---|---|---|
| `VITE_API_BASE_URL` | Production and Preview | The Render backend origin, e.g. `https://clinsure-ai-api.onrender.com` | **No.** `VITE_*` values are inlined into public JavaScript. Never put keys or passwords in one. |

The Gemini (or legacy Anthropic) key, if ever used, lives **only** in the backend environment. The shipped bundle was scanned for `sk-ant-`,
`ANTHROPIC_API_KEY` and `x-api-key`, and was clean (`smoke_ui` check).

## Deployment sequence (each step needs your go-ahead)
1. **Backend first** (`docs/deployment_backend.md`). Confirm `https://<backend>/api/health` returns `{"status":"ok"}`.
2. Link and configure (from `clinsure-ai/frontend`):
   ```bash
   vercel link                                   # create/select project "clinsure-ai"; writes .vercel/ (git-ignored)
   vercel env add VITE_API_BASE_URL production   # paste https://<backend>
   vercel env add VITE_API_BASE_URL preview      # same value
   ```
3. Build locally exactly as Vercel will: `vercel pull --yes && vercel build`.
4. **Preview:** `vercel`. This prints a preview URL.
5. Allow the preview origin on the backend: Render `ALLOWED_ORIGIN_REGEX`, e.g.
   `^https://clinsure-ai-[a-z0-9-]+-<your-vercel-team>\.vercel\.app$`. Check the exact pattern against the preview
   URL Vercel prints.
6. Test the preview:
   ```bash
   cd frontend && node scripts/smoke_ui.mjs https://<preview-url> --out ../evaluations/results/smoke_ui_preview.json
   cd .. && .venv/bin/python scripts/smoke_api.py https://<backend> --origin https://<preview-url> --label preview
   ```
7. **Your approval**, then production: `vercel --prod`.
8. Set the backend's `ALLOWED_ORIGINS` to the production URL and redeploy the backend. Re-run both smoke scripts
   with `--label production`.

Changing `VITE_API_BASE_URL` needs a redeploy, because the value is baked in at build time.
