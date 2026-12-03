# GreenComply

Sustainability compliance-as-a-service for MSMEs — auto-generates **BRSR**
(India/SEBI) and **CBAM** (EU) reports from operational data (electricity
bills, fuel use, production volume, waste logs, supplier data).

Demo dataset: a fictional exporter, **Himalayan Steel Works Pvt. Ltd.**
(Siliguri, West Bengal), fully seeded across 12 months.

```
frontend/    React + Vite + Tailwind CSS + Recharts
backend/     FastAPI (Python) — carbon accounting engine
 docs/        MODEL.md — how every number is calculated
database/    Supabase (Postgres) schema
```

## The calculation engine

Every figure the product shows is computed, not stored: activity data × a
published emission factor, classified into scope 1 / 2 / 3 per the GHG
Protocol, with IPCC AR6 GWP-100 for CH₄ and N₂O. The same engine produces
BRSR completeness (from the evidence linked to each NGRBC principle), the
CBAM certificate obligation (with the EU free-allocation phase-down), the
supplier risk index and the dashboard's compliance score — so the dashboard,
the reports and the exports cannot disagree.

Each calculation returns a SHA-256 audit hash over its canonical inputs and
outputs, so a filed report can be re-derived and checked for edits. Read
[`docs/MODEL.md`](docs/MODEL.md) for the formulas, the factor library with
its sources and uncertainties, and the stated limitations.

| Endpoint | What it computes |
|---|---|
| `GET /api/engine/catalogue` | factor library with provenance, GWP values, CBAM benchmarks and phase-down schedule, risk weights |
| `GET /api/engine/ledger` | the seeded 12-month activity ledger and its calculation |
| `POST /api/engine/calculate` | scope 1/2/3 emissions, intensity, data quality, uncertainty, audit hash |
| `POST /api/engine/cbam` | embedded emissions, benchmark comparison, chargeable emissions and certificate cost |
| `GET /api/engine/suppliers/risk` | weighted risk index per supplier with drivers |
| `GET /api/engine/brsr` | principle-wise BRSR completeness with matched and missing evidence |

The **Carbon Engine** page (`/app/engine`) is where this is visible: edit a
quantity or a factor, and the footprint, intensity, quality grade,
uncertainty band and audit hash recompute live.

## Quick start (demo mode — no setup required)

The backend runs out of the box against realistic in-memory seed data, so
you can demo the full product without configuring Supabase first.

**Backend**
```bash
cd backend
python -m venv .venv && source .venv/bin/activate   # optional
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

**Frontend** (separate terminal)
```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:5173. Log in with any email/password — demo mode
accepts anything and signs you in as Himalayan Steel Works.

The frontend also has its own local fallback data (`src/data/mockData.js`),
so every page still renders fully even if the backend isn't running.

## Connecting a real Supabase project

1. Create a project at [supabase.com](https://supabase.com).
2. In the Supabase SQL editor, run `database/schema.sql`.
3. Copy `backend/.env.example` to `backend/.env` and fill in:
   ```
   SUPABASE_URL=https://your-project.supabase.co
   SUPABASE_KEY=your-service-role-key   # Project Settings → API
   JWT_SECRET=<a long random string>
   ```
4. Seed the demo company (12 months of data, 14 suppliers, BRSR + CBAM
   records, documents):
   ```bash
   cd backend
   python -m app.seed
   ```
   Admin login defaults to `r.sengupta@himalayansteel.in`; override the email
   and password via `ADMIN_EMAIL` / `ADMIN_PASSWORD` in `backend/.env`
   before seeding (see DEPLOY.md). The seed also creates three partner
   organisations with their people, suppliers and evidence, which the Admin
   page lists.
5. Restart the backend — `GET /` will now report `"database": "supabase"`
   and every route reads/writes Postgres instead of the in-memory seed.
6. Point the frontend at Supabase directly for optional features (e.g.
   Storage) by copying `frontend/.env.example` to `frontend/.env` and
   filling in `VITE_SUPABASE_URL` / `VITE_SUPABASE_ANON_KEY`. The frontend
   always talks to the FastAPI backend for data — Supabase is used
   backend-side.

## API

Interactive docs at `http://localhost:8000/docs` once the backend is
running. Resource groups: `auth`, `company`, `data-sources`, `emissions`,
`reports` (BRSR + CBAM), `suppliers`, `dashboard`, `documents`, `engine`.

## Deployment notes

- `backend/Dockerfile` builds a standalone container (`uvicorn` on port
  8000).
- `frontend` builds to static files via `npm run build` (output in
  `frontend/dist/`) — deployable to any static host, with `VITE_API_URL`
  pointed at your deployed backend.
- No external paid services are required to run the demo end-to-end.
