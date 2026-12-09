# AGENTS.md — Obelytics

## Project overview

OBE (Outcome-Based Education) accreditation management platform. Two sub-projects:

- `backend/` — FastAPI (Python 3.12), SQLAlchemy async (asyncpg), Alembic, PostgreSQL 16, Redis; Cloudinary for file storage (logos)
- `frontend/` — Next.js 16 (App Router), React 19, TypeScript, Tailwind CSS 4, shadcn (base-nova style), openapi-fetch, zustand, react-query

Infrastructure (Postgres, Redis) runs via Docker Compose in `backend/`.

## Quick start

```powershell
# Terminal 1 — infrastructure
cd backend; docker compose up -d

# Terminal 2 — backend (activate venv first)
cd backend; .venv\Scripts\activate; uvicorn app.main:app --reload --port 8000

# Terminal 3 — frontend
cd frontend; npm run dev
```

Full setup guide: `SETUP.md`

## Commands

### Backend (run from `backend/` with venv activated)

| Command | Purpose |
|---|---|
| `uvicorn app.main:app --reload --port 8000` | Dev server |
| `pytest` | Run all tests (requires Docker running) |
| `pytest tests/integration/test_auth_flow.py::test_login_success -v` | Single test |
| `pytest --cov=app --cov-report=term-missing` | Tests with coverage |
| `ruff check .` | Lint |
| `ruff format .` | Format |
| `alembic upgrade head` | Apply migrations |
| `alembic revision --autogenerate -m "description"` | New migration |
| `python -m scripts.seed_reference_data` | Seed reference data |
| `python -m scripts.seed_superadmin` | Seed super admin |

### Frontend (run from `frontend/`)

| Command | Purpose |
|---|---|
| `npm run dev` | Dev server (port 3000) |
| `npm run build` | Production build |
| `npm run lint` | ESLint |
| `npm run typecheck` | TypeScript type-check (no emit) |
| `npm run generate:types` | Re-generate `types/api.d.ts` from live backend OpenAPI spec (backend must be running) |

## Architecture

### Backend structure

```
backend/app/
├── core/           # config, database, security, redis, storage, middleware
├── modules/        # domain modules (iam, org, curriculum, obe, assessment, attainment, approval, audit, notification, reporting, accreditation, ref_data, cqi, copilot, integrity, ai, authoring, workforce, improvement, evidence, mcp, live_docs, fydp, iqac)
├── shared/         # shared infra (events/outbox)
└── workers/        # arq background worker (reports, integrity reading/audits)
```

- Entry point: `app/main.py` — creates FastAPI app, registers routers
- Config: `app/core/config.py` — pydantic-settings, reads `.env`
- DB: async SQLAlchemy with asyncpg; sync URL uses psycopg2 (for Alembic)
- API prefix: `/api/v1`
- 19 Postgres schemas: `config`, `iam`, `org`, `curriculum`, `obe`, `assessment`, `attainment`, `approval`, `notification`, `events`, `audit`, `accreditation`, `reporting`, `copilot`, `cqi`, `integrity`, `ai`, `fydp`, `iqac`

### Frontend structure

```
frontend/
├── app/
│   ├── (auth)/       # login/register pages
│   ├── (dashboard)/  # main app (sidebar layout)
│   ├── (student)/    # student-facing pages
│   ├── api/          # BFF route handlers (login, refresh, logout)
│   └── layout.tsx
├── lib/
│   ├── api/          # openapi-fetch client (client.ts, auth.ts)
│   ├── stores/       # zustand stores (auth-store, app-store, notification-store)
│   └── utils.ts
├── types/
│   ├── api.d.ts      # generated from backend OpenAPI spec
│   └── index.ts
└── components/       # shadcn components
```

- Path alias: `@/*` maps to project root
- BFF pattern: auth tokens flow through `app/api/auth/` route handlers; refresh token stored in HttpOnly cookie
- Client-side API calls use `lib/api/client.ts` (openapi-fetch with interceptors)
- `X-Program-Id` header sent on client requests for scoped access

## Testing

- The full suite passes (586 tests, 2026-12-10); keep it green.
- Tests use a **separate `obelytics_test` database** (auto-created from main DB name + `_test` suffix)
- Docker must be running for tests
- pytest-asyncio with `asyncio_mode = "auto"` and session-scoped event loop
- Fixtures: `client` (HTTPX AsyncClient), `db_session`, `auth_headers` (Super Admin), `teacher_auth_headers`, `ml_auth_headers` (Module Leader)
- Each test gets a fresh engine with NullPool (prevents asyncpg cross-loop issues)
- Test structure: `tests/unit/`, `tests/integration/`, `tests/e2e/`

## Migrations

- Sequential naming: `0001_description.py` through `0075_...`; keep revision ids within 32 characters (the `alembic_version` column)
- Auto-generate from model changes: `alembic revision --autogenerate -m "what changed"`
- Always review generated file in `migrations/versions/` before applying
- Run from `backend/` with venv activated

## Key conventions

- Backend: ruff lint rules `E, F, I, N, W`; line length 100; Python 3.12 target
- Frontend: Next.js 16 has breaking changes — check `node_modules/next/dist/docs/` before writing Next.js code (see `frontend/AGENTS.md`)
- All API routes are under `/api/v1` prefix
- CORS must include `http://localhost:3000` for local dev
- Refresh tokens are HttpOnly cookies; access tokens are in-memory (zustand)
- A course outcome maps to exactly one PO: `PUT /mappings/co-po/{set_id}/entries` refuses a CO listed twice, and AI mapping suggestions are checked the same way
- Electives live in the curriculum's elective pool (`curriculum_course_slots` with `is_elective` and no semester); each semester's `elective_slots` says how many electives students take in it. A batch's semester page lists the semester's core courses, every elective (offered ones first) and other courses offered to the batch that term (`placement` CORE / ELECTIVE / OTHER)

## AI Congress upgrade (Oct–Dec 2026)

Planned AI features (assessment integrity auditor, CQI agent, accreditation evidence writer, copilot v2, AI gateway) are specified in `docs/ai-congress/`. Read `docs/ai-congress/README.md` before working on any AI feature — it lists the rules every AI feature must follow (advisory only, no student data to external models, fixed tools, traceable, overridable, measured).

Every model call goes through the AI gateway (`backend/app/modules/ai/`): it picks the organization's provider per feature (local Ollama or a hosted OpenAI-compatible API), redacts personal data before external calls, and logs usage to `ai.calls`. Never call a model API directly from a feature. In tests, use `tests/ai_fakes.py` (`FakeBackend`, `use_fake_ai`) — no model server or worker needed.

The integrity auditor (`backend/app/modules/integrity/`) and the improvement plans (`improvement/`) are the module leader's review work: only module leaders (for the sections of courses they lead), coordinators and super admins hold `integrity.*`; section teachers enter marks and write the end report, nothing more (migration 0074). The auditor reads papers and runs audits as background jobs: in development they run in the API process (`INTEGRITY_JOB_RUNNER=inline`); in production the arq worker runs them. `scripts/integrity_gold_set.py` builds and scores the faculty gold set — keep its inputs and outputs in `private/`.

`docs/ai-congress/strategy/` is local-only and gitignored. Never commit it; this repo is public. Task status lives in `docs/ai-congress/strategy/00_TRACKER.md` (local).

## FYDP (Final Year Design Project)

**Hidden from the site** (`FYDP_GUIDEBOOK_ENABLED = false` in `frontend/lib/features.ts`): the department runs the FYDP on another platform and only uploads marks (next section). The code, API and tests stay; flip the flag to bring back the pages and navigation.

`backend/app/modules/fydp/` runs the department's FYDP guidebook: groups, the five checkpoints (proposal, Title Defense, Phase-I, Pre-Defense, Final Defense), boards, per-CO marks from supervisor and examiner, deliverables, supervision follow-ups and the Pre-Defense readiness check. The guidebook's rules are data in `guidebook.py` (v2.1) and are stored per organization as a policy; the gates in `gates.py` are pure functions. Decided marks reach OBE attainment through `obe_link.py`, never by writing attainment directly. See `docs/fydp.md`. The guidebook PDF is an official university document: it lives in `private/`.

## FYDP marks

FYDP (`THESIS_DEFENSE`, shown as "FYDP") courses are marked once per CO, like a lab final: FINAL marksheet columns, one per CO. Each CO's full marks are set on the course when it is created (`courses.fydp_co_marks`, CO1–CO12). The FYDP itself runs on another platform, so the final marks arrive as a spreadsheet: `/fydp-marks/*` (`backend/app/modules/assessment/fydp_import.py` reads the file, `fydp_import_service.py` checks and saves it). A section without FYDP columns gets them from the course's CO marks on its first upload (or, if the course has none, from headers like "CO1 (10)"). The FYDP Committee (`fydp.marks.upload`, page `/fydp-marks`) and coordinators upload for every section of a course and semester; section teachers for their own section. Nothing is saved until the same file passes the check again on import, and the marksheet rules apply (section teacher scope, locked results, active semester). Absent means absent for the whole FYDP, as in the marksheet.

## IQAC (quality assurance)

`backend/app/modules/iqac/` keeps quality frameworks and the evidence repository. A framework (standards and criteria) is data stored per organization; `bac.py` is the BAC template (10 standards, 66 criteria, taken from a 2025 BAC training deck: check against BAC's official manual), installed with `POST /iqac/frameworks/bac` and editable afterwards. Evidence documents are uploaded once (a file already in the repository is refused by its SHA-256), kept as numbered versions in Cloudinary (raw folder `iqac`), and linked to any number of criteria. A document is PENDING_REVIEW until an IQAC reviewer verifies or rejects it (with a reason); a new version sends it back to review, and nobody but a Super Admin may review a version they uploaded. A criterion is MET when it has `min_evidence` verified documents that haven't passed `valid_until`; coverage is computed on read. Roles: IQAC Director (everything), IQAC Officer (upload, verify), Department QA Focal Person (their department's documents), External Reviewer (read-only, verified documents only). Program Coordinators may upload but not verify. Downloads use signed, expiring links when `CLOUDINARY_API_KEY`/`_SECRET` are set; without them the plain delivery URL is used, and Cloudinary free accounts refuse to deliver PDFs that way unless "Allow delivery of PDF and ZIP files" is on. The work plan (`workplan.py`) is one plan per academic year: DRAFT while the IQAC (`iqac.plan.manage`: Director, Officer) writes it, APPROVED by the IQAC Director (`iqac.plan.approve`), CLOSED (read-only) at year end. Each activity has an owner (staff with IQAC access, notified when assigned), a department, a due date and the criteria it serves. Progress is reported only on an approved plan, by the owner, the department's QA focal person or the IQAC; an activity is DONE only with evidence from the vault attached, CANCELLED only with a reason, and overdue when open past its due date (computed). Each criterion shows its open activities, and a framework counts the gaps nobody is working on; "Plan for the gaps" (`POST /iqac/plans/{id}/suggest`) adds an activity for each. The CQI register (`cqi_register.py`, `iqac.cqi.manage`: Director, Officer) numbers improvement items CQI-001, CQI-002… per organization; each comes from an attainment gap, a meeting decision, a survey, an audit or an external review. An item moves IDENTIFIED → PLANNED (root cause, action, due date; written by its owner, the department's QA focal person or the IQAC) → IMPLEMENTED (only with evidence from the vault attached) → reviewed by the IQAC, never by the owner (Super Admin aside): effective closes it, not effective sends it back to PLANNED as a new cycle and tells the owner. Items can be DROPPED with a reason. An item raised from a program's PO attainment gap marks the gap ADDRESSED while it is open (`sync_po_gap`); CO gaps stay with the course improvement plans. Meetings keep agenda, attendees, minutes and decisions (each decision is a register item); a meeting is visible to the IQAC and its attendees until finalized, then to everyone with IQAC access. Finalizing locks it and can file the minutes as a PDF (`pdf.py`, no PDF library) in the evidence vault, waiting for review like any upload. An item raised from a PO gap is also checked automatically (`effectiveness.py`): whenever results are published, the gap detector compares the program's attainment of that PO in the latest later term with the gap and the target (MET, IMPROVED or NOT_IMPROVED). The check is advisory and shown on the item; the IQAC still reviews. The dashboard (`dashboard.py`, `/iqac`) shows a quality score: a weighted mix of evidence readiness, work-plan delivery, CQI follow-through, PO attainment and stakeholder satisfaction, each part shown with its weight, parts with no data left out. It is an internal indicator, not a BAC rating. The annual report (`GET /iqac/reports/annual`) is a PDF generated from the same records and can be filed in the vault. Surveys (`surveys.py`, `iqac.survey.manage`: Director, Officer) start from built-in question sets (student, alumni, employer, faculty) and are answered anonymously through a public link and QR code (`/survey/<token>`, API under `/public/surveys`): no login, no name, no IP address kept; one answer per browser; submissions per address are capped per hour in Redis. Results can be filed in the vault, and a low-rated question can become a register item. Faculties (`org.faculties`, managed on the Departments page with `department.create`) group departments; a department may have none. `/iqac/faculties` lists every faculty, then its departments, then a department page with two tabs: BAETE and BAC (`structure.py`, `GET /iqac/faculties`, `/iqac/faculties/{id}`, `/iqac/departments/{id}/accreditation`; departments without a faculty are grouped under the id `unassigned`). BAETE applies only to engineering programs (`programs.is_engineering`, set on the program); `baete.py` is the BAETE template (9 criteria, 41 sub-criteria, summarised from ACC-MAN-02 v3.0: check against the manual), installed with `POST /iqac/frameworks/baete`. A department's readiness for a body uses the same coverage rule as the standards page; the BAETE tab also shows each engineering program's PO attainment in its latest term with results (the CQI detector's rule). Those tabs are the department's Quality Standards section; the department page (a layout over `…/departments/{id}`) also has Evidence Vault, Work Plan, CQI Register and Surveys sections (`/evidence`, `/plan`, `/cqi`, `/surveys` under it): the sidebar's pages, locked to the department (`scope` prop), with the department's own counts (`GET /iqac/evidence/counts` and `/iqac/cqi/counts` take `department_id`). The sidebar keeps the institution-wide pages; meetings, the dashboard, plan approval and framework editing are only there. Department QA focal persons land on `/iqac/my-department`, which forwards to their department's page. Pages: `/iqac/faculties`, `/iqac` (dashboard), `/iqac/standards`, `/iqac/evidence`, `/iqac/plan`, `/iqac/cqi`, `/iqac/meetings`, `/iqac/surveys`. Synthetic demo: `python -m scripts.seed_iqac_demo --org-id <demo org>`.

## CQI (continuous improvement)

`backend/app/modules/cqi/` keeps attainment gaps: a CO gap per section offering, a PO gap per program and term. Each curriculum sets two values: the CO threshold (`threshold_co_score_pct`; a student passes a CO at or above it, and a CO is attained when at least that share of students pass) and the PO target (`po_target_pct`, default 50; a PO is attained when more than that share of students pass it, and a program's PO mean at or below it is a gap). Changing either on a curriculum recomputes its published sections. The attainment engine finds them whenever a section's result is published; it reads the section's locked assessments if it has any, otherwise the marksheet (the same figures as the marksheet's attainment view). Coordinators (`cqi.gap.waive`) see their programs' gaps on `/cqi` and can waive or reopen one with a reason (audit-logged); teachers and module leaders see only the CO gaps of sections they teach or lead. A CO gap is ADDRESSED while an improvement plan for its section has an accepted action for that CO. After a change to how attainment is computed, run `python -m scripts.recompute_attainment` (idempotent; waivers are kept).

## Never commit (this repo is public)

- Credentials: `*_credentials.md`, real `.env` files (only `*.example` files are committed), database backups
- Real student or faculty data: faculty lists, real rosters, real marks. Committed setup packages must stay synthetic (`@student.example.edu` emails, sequential IDs)
- Official university documents (e.g. syllabus `.docx` sources)
- `docs/ai-congress/strategy/`
- Put any real institutional data in `private/` (gitignored). When adding a new kind of sensitive file, add a `.gitignore` rule in the same change

## Environment

- Backend `.env` in `backend/` — defaults match Docker Compose (no edits needed for local dev)
- Frontend `.env.local` in `frontend/` — needs `NEXT_PUBLIC_API_URL=http://localhost:8000`
- Non-standard ports: Postgres on **5434**, Redis on **6381** (not defaults)
