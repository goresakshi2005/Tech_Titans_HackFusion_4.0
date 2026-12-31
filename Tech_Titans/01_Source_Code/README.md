# Source code

| Folder | What is in it | Where it lives in the team's working repository |
|---|---|---|
| `Frontend/` | The web app: citizen app, officer console, open figures, kiosk, simulated WhatsApp chat. React 19, Vite 7, TypeScript, Tailwind 4 | `apps/web` |
| `Backend/` | The API and the agents: FastAPI, SQLAlchemy, LangGraph pipeline, tools, rules, scheduler, and the automated tests (`tests/`) | `apps/api` |
| `Database/` | `schema.sql` (every table; it is applied at each start) and `data/`: the organisers' three CSV files and their policy updates V2 to V4 | `apps/api/app/db/schema.sql`, `data/` |
| `Other_Files/` | `docker-compose.yml` for this folder layout, the single-container `Dockerfile.deploy`, `.env.example`, `scripts/`, the n8n workflows and the detailed documents (`docs/`) | repository root |

## Start it

```
cd 01_Source_Code/Other_Files
cp .env.example .env        # add the keys you have; see 06_Setup_Instructions/Environment_Configuration.md
docker compose up --build
```

Then open http://localhost:5173/citizen and http://localhost:5173/officer.
The full steps are in `06_Setup_Instructions/Installation_Guide.md`.

## Notes on this layout

- The project is developed in the layout `apps/api`, `apps/web`, `data`. The files here are the same files, copied into the
  folders the organisers asked for. `Other_Files/docker-compose.yml` was adjusted to these folders.
- `Other_Files/Dockerfile.deploy`, `docker-compose.original.yml` and the helper scripts in `Other_Files/scripts/` are written
  for the original layout (they refer to `apps/api`, `apps/web` and `data`). To use them, clone the working repository:
  https://github.com/goresakshi2005/NivaranAI-Grievance_Redressal
- When the backend is started without Docker from `Backend/`, set `DATA_DIR` to the full path of `Database/data`.
- No key, password or token is in these files. `.env.example` holds names and safe defaults only.
