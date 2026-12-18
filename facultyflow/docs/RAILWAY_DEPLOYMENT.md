# Deploying FacultyFlow to Railway

The repository is already set up for Railway. `railway.json` (repo root) builds the root `Dockerfile`: React is built in a Node stage and served by FastAPI. The start command is `python entrypoint.py` (Alembic migrations, then uvicorn on `$PORT`), and the health check is `/health`. Railway terminates HTTPS at its edge, so the app itself serves plain HTTP inside the container.

Until the service has a public domain, the n8n workflows keep the placeholder `https://YOUR-FACULTYFLOW-HOST`. Do not replace it with a guess.

## 0. Get the code to where Railway can see it

Railway deploys either from a GitHub repository or from your machine with the CLI.

- **GitHub:** Railway builds whatever is on the connected branch. The WhatsApp integration and the Vite fix are only in this local checkout until they are committed and pushed. The push to `KiranKumarKM666/C-P` was refused (403), so either get collaborator access or fork the repo, then connect that repo.
- **CLI (no push needed):** after `railway login` and `railway link`, run `railway up` from the repo root. It uploads the local working tree and builds it with the same `railway.json`. Gitignored files (`.env`, `*.db`, `venv/`) are not uploaded.

## 1. Create the project and database

1. railway.com → **New Project** → **Deploy from GitHub repo** (or **Empty project** if you will use `railway up`).
2. In the project, **+ Create → Database → PostgreSQL**.
3. Open the app service → **Settings**:
   - **Root directory:** leave empty (repo root; `railway.json` and `Dockerfile` live there).
   - Railway picks up `railway.json`, so the build should say *Dockerfile*.

## 2. Variables (app service → Variables)

| Variable | Value | Notes |
| --- | --- | --- |
| `DATABASE_URL` | `${{Postgres.DATABASE_URL}}` | Reference variable; Railway fills it in. `postgres://` is normalised automatically. |
| `ENVIRONMENT` | `production` | Makes `SECRET_KEY` mandatory and closes unsigned legacy webhooks. |
| `SECRET_KEY` | 64+ random characters | `python -c "import secrets;print(secrets.token_urlsafe(64))"`. Changing it logs everyone out and invalidates pending WhatsApp confirmation codes. |
| `FORWARDED_ALLOW_IPS` | `*` | Trust Railway's proxy headers, so the login rate limit is per user IP rather than shared by the whole college. |
| `AI_PROVIDER` | `mock` | Or `gemini` / `openai` with its API key. |
| `SEED_DEMO_DATA` | *(unset)* | Set `true` only for a throwaway demo; it creates demo accounts with known passwords. |
| `TEACHER_WHATSAPP_ENABLED` | `false` | Turn on only when testing WhatsApp (see step 6). |
| `TEACHER_WHATSAPP_WORKER_KEY` | random | Same value goes into the n8n credential `FacultyFlow teacher worker header`. |
| `TEACHER_WHATSAPP_N8N_WAKE_URL` | n8n webhook URL | Production URL of the **New WhatsApp message** node in workflow 07, so replies go out instantly. |
| `TEACHER_WHATSAPP_IMAGES` | `false` | Photo reading needs a vision `AI_PROVIDER`; leave off with `mock`. |
| `PARENT_WHATSAPP_ENABLED` | `false` | Parent notifications stay off unless you are testing them. |
| `PARENT_WHATSAPP_VERIFY_TOKEN` | random | You invent it; you type the same value into Meta's webhook form. |
| `PARENT_WHATSAPP_APP_SECRET` | Meta App Secret | App dashboard → App settings → Basic. |
| `PARENT_WHATSAPP_PHONE_NUMBER_ID` | your Phone Number ID | From WhatsApp → API Setup (an ID, not a secret). |
| `PARENT_WHATSAPP_WORKER_KEY` | random | Only if you also use the parent workflows. |

Never put the WhatsApp access token here; it lives only in n8n. The full variable list is in `facultyflow/backend/.env.example`.

## 3. Deploy and get the URL

1. Deploy (push to the branch, or `railway up`).
2. Logs should show `[DEPLOY] Running Alembic migrations...`, `Database initialized`, then `Starting FacultyFlow server`.
3. App service → **Settings → Networking → Generate Domain**. You get `https://<name>.up.railway.app`. That is the real value for `YOUR-FACULTYFLOW-HOST`.

## 4. Smoke test (replace HOST)

```powershell
curl.exe https://HOST/health
curl.exe "https://HOST/api/parent-notifications/meta?hub.mode=subscribe&hub.verify_token=WRONG&hub.challenge=1"
curl.exe -X POST https://HOST/api/teacher-whatsapp/worker/claim
```

Expected:
- **Health check:** `{"status":"ok",...}`
- **Verify with a wrong token:** `403`
- **Claim with no key:** `401` (`503` if `TEACHER_WHATSAPP_ENABLED` is not `true`)

## 5. First admin account

With `SEED_DEMO_DATA` unset, the database starts empty. Create the HOD account the same way you do locally, or seed once for a demo and then change the demo passwords.

## 6. Turn on WhatsApp (after the URL exists)

1. Meta webhook callback: `https://HOST/api/parent-notifications/meta`, verify token = `PARENT_WHATSAPP_VERIFY_TOKEN`, subscribe to `messages`. See [WHATSAPP_META_SETUP.md](WHATSAPP_META_SETUP.md).
2. Set `TEACHER_WHATSAPP_ENABLED=true` and redeploy.
3. Link a test teacher: `PUT /api/teacher-whatsapp/teachers/{user_id}`.
4. Give the URL to Claude to update the five n8n workflows. Then create the two n8n credentials, and publish only **FacultyFlow - WhatsApp Inbound Router**.

## Known limits

- `FORWARDED_ALLOW_IPS=*` trusts the client-supplied part of `X-Forwarded-For`. A determined attacker can rotate fake IPs to get past the per-IP login limit. Upgrade to a shared rate limiter (for example Redis) if that matters.
- The login rate limit and the AI chat memory are per process. Keep the service at **1 replica**.
- If Alembic fails, `entrypoint.py` falls back to `create_all`, which creates missing tables but not column changes. Read the deploy log after each deploy.
- The free/trial Postgres has no automatic backups. Enable backups before real attendance data goes in.
