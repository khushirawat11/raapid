# MedNexa — frontend

React 18 + Vite + TypeScript, plain CSS design tokens, no UI kit, no router or chart library.
Fonts (Inter, IBM Plex Mono) are bundled via `@fontsource`, so it works offline.

```bash
cd frontend
npm install
npm run dev        # http://localhost:5173 ; /api is proxied to http://127.0.0.1:8000
npm run build      # type-checks (tsc --noEmit) then builds to dist/
```

Start the backend first (see root README). Types in `src/services/types.ts` mirror
`backend/app/schemas/models.py`; endpoints are listed in `docs/api_contract.md`.

## Pointing at a different backend
Set `VITE_API_BASE_URL` (see `.env.example`) to the backend origin, e.g. `https://api.example.com`
(trailing slash is stripped). Empty or unset keeps same-origin requests, so the dev proxy keeps working.
The value is public and must never hold a secret. The backend must allow the frontend origin via CORS in that case.

## Layout
`src/pages` (six pages), `src/components` (Icon, ui primitives, CaseView, Evidence), `src/hooks` (useAsync, hash router), `src/services` (api client, types), `src/styles/global.css` (tokens + styles).
