# Installation guide

Nivaran AI is one FastAPI backend, one PostgreSQL database with pgvector, and one React web app.
There are three ways to see it. Choose the first if you only want to try it.

| Way | Needs | Time |
|---|---|---|
| 1. Open the live site | A browser | None |
| 2. Run it with Docker | Docker Desktop | 10 to 15 minutes on first start |
| 3. Run it without Docker | Python 3.12, Node.js 20, PostgreSQL 16 with pgvector | 20 to 30 minutes |

## 1. The live site

https://nivaranai-grievance-redressal-git-1030925645259.asia-southeast1.run.app

- Citizen app: `/citizen` (register, then file a complaint by chat or voice).
- Officer console: `/officer`. It asks for the officer access token, which the team gives to the evaluators separately,
  because it is a password.
- Open figures, no sign-in: `/public`. Kiosk: `/kiosk`. Simulated WhatsApp chat: `/whatsapp`.

## 2. With Docker (recommended for a local run)

1. Install Docker Desktop and start it.
2. Get the code:
   ```
   git clone <this repository>
   cd Tech_Titans/01_Source_Code/Other_Files
   ```
3. Create the settings file:
   ```
   cp .env.example .env
   ```
   Open `.env` and set at least `OFFICER_API_TOKEN` (any long word; it is the officer password) and `GEMINI_API_KEY`
   (free at https://aistudio.google.com/api-keys). Every setting is explained in `Environment_Configuration.md`.
4. Start everything:
   ```
   docker compose up --build
   ```
   The first start downloads a 120 MB language model and indexes the 800 past cases. Wait until the log shows
   `Application startup complete`.
5. Open:
   - http://localhost:5173/citizen (citizen app)
   - http://localhost:5173/officer (officer console; enter your `OFFICER_API_TOKEN`)
   - http://localhost:8000/docs (the API, interactive)
6. Optional, load demo complaints (a few minutes with the real AI):
   ```
   curl -X POST http://localhost:8000/api/admin/seed/demo -H "Authorization: Bearer <OFFICER_API_TOKEN>"
   ```
7. Stop it with `Ctrl+C`, then `docker compose down`. Add `-v` to also delete the database.

**Without any key** the app still starts: every complaint then goes to an officer without a category, which shows the
safety behaviour but not the AI.

If port 8000 or 5173 is taken, set `API_PORT` and `WEB_PORT` in `.env`.

## 3. Without Docker

1. **Database.** Create a PostgreSQL 16 database and enable pgvector:
   ```
   CREATE DATABASE nivaran;
   \c nivaran
   CREATE EXTENSION IF NOT EXISTS vector;
   ```
   The tables are created by the backend at its first start (`01_Source_Code/Database/schema.sql`).
2. **Backend.**
   ```
   cd Tech_Titans/01_Source_Code/Backend
   python -m venv .venv
   .venv/Scripts/python -m pip install -e ".[test]"        # Linux or macOS: .venv/bin/python
   ```
   Set the settings as environment variables:
   ```
   export DATABASE_URL=postgresql+psycopg://<user>:<password>@localhost:5432/nivaran
   export DATA_DIR=<full path to>/Tech_Titans/01_Source_Code/Database/data
   export OFFICER_API_TOKEN=<a long word>
   export GEMINI_API_KEY=<your key>
   export PUBLIC_API_BASE_URL=http://127.0.0.1:8000
   .venv/Scripts/python -m uvicorn app.main:app --port 8000
   ```
3. **Frontend**, in a second terminal:
   ```
   cd Tech_Titans/01_Source_Code/Frontend
   npm install
   VITE_API_PROXY_TARGET=http://127.0.0.1:8000 npx vite --port 5173
   ```
4. Open http://localhost:5173/citizen and http://localhost:5173/officer.

## Run the automated tests

The tests need a database and no keys. They create and use their own database (`nivaran_test`), so they never touch
your data. Never point them at a hosted or shared database.

```
cd Tech_Titans/01_Source_Code/Backend
export DATABASE_URL=postgresql+psycopg://nivaran:nivaran@localhost:5432/nivaran
export DATA_DIR=<full path to>/Tech_Titans/01_Source_Code/Database/data
.venv/Scripts/python -m pytest -q          # 798 tests, about 9 minutes

cd ../Frontend
npm test                                    # 191 tests, under a minute
```

The tests of the seven extensions are `Backend/tests/test_x1_policy.py` to `test_x7_escalation.py`.
What each one checks is in `04_Test_Cases/Test_Cases.pdf`.

## Optional parts

| Part | How to switch it on |
|---|---|
| Emails with buttons to departments (n8n) | `docker compose --profile automation up -d`, then `sh n8n/setup.sh`; set `WEBHOOK_MODE=n8n`. See `Other_Files/n8n/README.md` |
| Real emails to citizens (Gmail) | Set the five `SMTP_` values; see `Environment_Configuration.md` |
| Public traces (Langfuse) | Set the two Langfuse keys |
| Server-side voice input | Set `SARVAM_API_KEY`. Without it, Chrome and Edge use the browser's own speech recognition |
| AI opinion on repair photos | `PHOTO_CHECK_ENABLED=true` |

## If something goes wrong

| What you see | What to do |
|---|---|
| The officer console says the token is wrong | Use the value of `OFFICER_API_TOKEN` in `.env`; restart after changing it |
| Complaints are not classified | `GEMINI_API_KEY` is missing or over its free limit. Lower `LLM_MAX_CALLS_PER_MINUTE` |
| The first start seems stuck | It is downloading the language model and indexing 800 cases. Wait a few minutes |
| The microphone does not work | Browsers allow it only on `localhost` or HTTPS |
| `could not open extension control file ... vector` | The database has no pgvector. Use the Docker image `pgvector/pgvector:pg16` |
