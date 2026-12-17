# Listing Desk (web shell)

Vite + React SPA for the Listing Desk gateway. This package is the shared shell only; feature screens live under `src/features/`.

## Prerequisites

- Node.js 20+
- Redis running locally (same as the agent API)
- Python environment for the repo gateway

## Run locally

From the **repository root**:

1. Start Redis.
2. Start the API: `python main.py api` (default port **8000**).

From **`web/`**:

```bash
npm install
npm run dev
```

The dev server proxies API paths to `http://127.0.0.1:8000` with `credentials: 'include'` so the HttpOnly account cookie from `POST /login` is sent on same-origin requests.

## Scripts

| Script | Purpose |
| --- | --- |
| `npm run dev` | Vite dev server |
| `npm run build` | Production build (`tsc` + `vite build`) |
| `npm run preview` | Preview production build |
| `npm run lint` | Oxlint |

## Proxied API paths

`/login`, `/search`, `/listings`, `/ask`, `/watchlist`, `/sessions`, `/jobs`, `/sources`, `/desk`, `/users`, `/admin`, `/health`

Streaming routes under `/ask` and `/sessions` use a non-buffering proxy timeout configuration in `vite.config.ts`.

## Shell-owned layout

- `src/api/client.ts` — fetch wrapper (empty base URL)
- `src/app/` — Redux client auth slice, React Query client
- `src/components/layout/AppShell.tsx` — header + outlet
- `src/routes/router.tsx` — merges lazy feature `routes` exports
- `src/features/*/routes.tsx` — stubs; feature workers replace these