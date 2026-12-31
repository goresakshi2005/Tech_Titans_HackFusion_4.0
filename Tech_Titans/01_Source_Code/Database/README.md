# Database

- **`schema.sql`**: every table, index and column. The backend applies it at each start (`CREATE ... IF NOT EXISTS`), so a
  new or an existing PostgreSQL 16 database with the `pgvector` extension is brought up to date automatically. The copy the
  backend reads is `Backend/app/db/schema.sql`; this one is the same file, placed here to be easy to find.
- **`data/grievance_category_master.csv`** (30 categories), **`data/department_directory.csv`** (20 departments) and
  **`data/mock_grievance_history.csv`** (800 past cases): the organisers' files, unchanged. They are the only data the
  system starts with. Policy is read from the category table at run time; no list is written into the code.
- **`data/policy_updates/`**: the organisers' policy versions V2, V3 and V4 and the deliberately wrong files, used by
  Extension 1 (live policy changes).
- **`data/HackFusion_Dataset_Guide.pdf`**: the organisers' description of the data.

Engine: PostgreSQL 16 with pgvector (Docker image `pgvector/pgvector:pg16`). The live site uses a hosted PostgreSQL
with pgvector (Supabase).
