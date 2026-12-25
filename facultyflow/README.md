# FacultyFlow
AI-assisted attendance, internal marks (CIE), deficit detection, advisories, timetable management, and reports. **AI only drafts; the teacher decides.**

## Institutional Curriculum (BITM AI & ML — Sem III B)
- **Institution**: Ballari Institute of Technology & Management (BITM)
- **Department**: AI & ML (`2026-2027 Odd`, Section `III B`, Room `LH-3 APG-BLOCK 2nd Floor`, W.E.F `07.09.2026`)
- **Subjects**: `1BMDA301`, `1BAI302`, `1BAI303`, `1BAI304`, `1BAI305`, `1BBFE309`, `1BAI306L`, `1BAI307L`, `1BAI308L`, plus `Community Project`, `Proctoring`, and `NSS/PE/YOGA`.

## Run it
```bash
cd facultyflow/backend
python -m venv venv && source venv/bin/activate      # Windows: venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                                 # set SECRET_KEY, AI provider
SEED_DEMO_DATA=true python -m app.seed               # Dev/test seeding only
uvicorn app.main:app --reload
```
Open http://localhost:8000 (app) or http://localhost:8000/docs (API docs).

## Seed & Environment Passwords
- `SEED_DEMO_DATA=true` (non-production only) enables `app.seed` demo cohort seeding (`3BR25AI001`..`3BR25AI015`).
- Override default dev seed passwords via `SEED_ADMIN_PASSWORD`, `SEED_FACULTY_PASSWORD`, and `SEED_STUDENT_PASSWORD` (dev defaults when `SEED_DEMO_DATA=true` and `ENVIRONMENT != "production"`: `BitmAdmin@2026` / `BitmFaculty@2026` / `BitmStudent@2026`).
- In `ENVIRONMENT=production`, unconfigured seed passwords are generated cryptographically at random.
- Staff accounts include `hod@college.edu` (HOD/Admin) and BITM AI & ML faculty (`likitha@bitm.edu`, `mallikarjuna@bitm.edu`, `tukaram@bitm.edu`, `praveen.ctm@bitm.edu`, `vidyavathi@bitm.edu`, `javeriya@bitm.edu`, `veerendra@bitm.edu`, `hemasai@bitm.edu`, `shruthi.a@bitm.edu`, `aravind@bitm.edu`, `proctor.aiml@bitm.edu`, `lakshmireddy@bitm.edu`).

## AI providers (.env)
`AI_PROVIDER=mock` (default, no key), `gemini`, `openai` or `ollama` (local, best for privacy).
If the AI fails, a template draft is used. Only first name, course, attendance %, CIE % and issue are sent.

## Tests & Quality Checks
```powershell
cd facultyflow/backend
python -m pytest -q
python -m ruff check app tests alembic
python -m mypy app
```

## Layout
- `app/models.py` tables, `schemas.py` validation, `auth.py` JWT + role/ownership checks, `sanitize.py` escaping & password policy
- `app/services/` analytics (rule engine), policy calculations, uploads (Pandas), AI, reports (PDF/Excel), student credentials
- `app/routers/` REST endpoints, `app/seed.py` BITM AI & ML Sem III B curriculum & dev seeding
- `frontend-react/` Vite + React + Tailwind source; built static assets served from `frontend/`
