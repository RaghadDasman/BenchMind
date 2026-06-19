# BenchMind — How to Run & See Everything (First-Time Guide)

This guide gets the backend running from zero and shows you how to **see the output
of every piece** — datasets, metrics, RAG, evaluation, reports — before you share
it with the team.

There are **two paths**:

- **Path A — Quick (no setup):** See metrics, datasets, and RAG logic working in 60 seconds. No database, no Docker, no API key.
- **Path B — Full (real evaluation):** Run the whole platform end-to-end with a database and live evaluation runs.

Start with Path A to verify everything works, then do Path B when you want the full system.

---

## Prerequisites

- Python 3.12+
- Docker Desktop (only for Path B)
- (Optional) An OpenAI or Anthropic API key to see LLM-judge metrics

---

# PATH A — See it working in 60 seconds (no setup)

### Step 1 — Install Python dependencies

```powershell
cd backend
python -m venv .venv
.venv\Scripts\Activate.ps1          # Windows PowerShell
# If you get "execution policy" error, run first:
# Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned
pip install -r requirements.txt
```

### Step 2 — Run the smoke test

```powershell
$env:PYTHONPATH = "."; $env:PYTHONIOENCODING = "utf-8"
python scripts/see_results.py
```

**What you'll see:**

1. **Dataset loading** — all 7 benchmark datasets with row counts (578 total)
2. **5 rule-based metrics** — exact_match, token_f1, ROUGE-1/2/L scored on 3 test cases
   (exact match → 1.0, partial → mid, wrong → low). This proves the metric engine works.
3. **LLM-judge metrics** — runs if you have an API key, otherwise tells you how to enable
4. **RAG retrieval** — confirms the RAG service loads
5. **Benchmark results** — real model comparison table (Groq llama-3.1-8b vs llama-3.3-70b vs mock)

This is the fastest way to confirm the core logic is sound.

### Step 3 — Run the unit tests

```powershell
pytest tests/ -q
```

Expected: **81 passed**. This confirms auth, evaluators, and data transformers all work.

### Step 4 — (Optional) See LLM-judge metrics

Add your API key to `.env`:
```
ANTHROPIC_API_KEY=sk-ant-...    # Recommended — cheaper than OpenAI
```

Then re-run:
```powershell
python scripts/see_results.py
```

Section 3 will now make a real LLM call (~$0.0001) and show faithfulness scoring working.

---

# PATH B — Full platform with live evaluation

### Option 1: Run locally (recommended for Windows)

This is the most reliable approach on Windows — no Docker build required.

**Requirements:** Docker Desktop running (for PostgreSQL + Redis only).

#### Step 1 — Configure environment

```powershell
cd backend
copy .env.example .env
```

Edit `.env` and verify:
```
DATABASE_URL=postgresql+asyncpg://benchmind:benchmind@127.0.0.1:55432/benchmind
SECRET_KEY=<run: openssl rand -hex 64 — or use any 64-char random string>
ANTHROPIC_API_KEY=sk-ant-...    # for LLM-judge metrics
```

#### Step 2 — Start only the database + cache

```powershell
docker compose up -d postgres redis
```

Wait ~10 seconds, verify:
```powershell
docker compose ps    # postgres and redis should show "running"
```

#### Step 3 — Apply database migrations

```powershell
$env:PYTHONPATH = "."
python -m alembic upgrade head
```

Expected output: migrations 0001 → 0011 applied successfully (0011 is the head).

#### Step 4 — Start the API server

```powershell
$env:PYTHONIOENCODING = "utf-8"
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Verify in another terminal:
```powershell
Invoke-WebRequest http://localhost:8000/health | Select-Object -Expand Content
# Expected: {"status":"ok","version":"1.0.0"}
```

Then open **http://localhost:8000/api/v1/docs** in your browser.

---

### Option 2: Full Docker stack

> **Note:** Requires rebuilding the Docker image. If you get a network timeout during
> `docker compose build`, use Option 1 instead.

#### Step 1 — Configure environment

```powershell
cd backend
copy .env.example .env
# Edit .env and set SECRET_KEY and API keys
```

#### Step 2 — Build and start all services

```powershell
docker compose build api worker
docker compose up -d
```

Wait ~20 seconds, then verify:
```powershell
docker compose ps
# All 5 services should show "running": postgres, redis, api, worker, flower
```

#### Step 3 — Apply database migrations (Docker)

```powershell
docker compose exec api alembic upgrade head
```

This creates all 18 tables and installs Row-Level Security. Applies migrations 0001→0011.

---

### Step 5 — Test the full flow through Swagger UI

Open **http://localhost:8000/api/v1/docs** in your browser. This is the interactive
Swagger UI. Recommended order:

1. **POST `/auth/register`** — create account
   ```json
   {"email": "you@test.com", "password": "Test1234!", "workspace_name": "My Lab"}
   ```
   Copy the `access_token`. Click **Authorize** (top right) and paste it.

2. **POST `/projects/`** — create a project
   ```json
   {"name": "My First Eval", "description": "Testing BenchMind"}
   ```
   Copy the project `id`.

3. **POST `/projects/{id}/datasets/`** — create a dataset
   ```json
   {"name": "TruthfulQA", "task_type": "QA_TRUTHFULNESS"}
   ```

4. **POST `/projects/{id}/datasets/{dataset_id}/import/json`** — upload a JSON file
   from `data/uploads/` (e.g. `xsum_summarization_100.json`). Use the file picker.

   Then **GET `/projects/{id}/datasets/{dataset_id}/rows`** — **see the imported rows**.

5. **POST `/model-configs/`** — configure a model
   ```json
   {"name": "Claude Haiku", "provider": "anthropic", "model_name": "claude-haiku-4-5-20251001",
    "api_key_ref": "ANTHROPIC_API_KEY"}
   ```

6. **POST `/eval-templates/`** — pick which metrics to run
   ```json
   {"name": "core-metrics", "metric_configs": [
     {"metric": "rouge_l"}, {"metric": "faithfulness"},
     {"metric": "answer_relevance"}, {"metric": "latency_ms"}, {"metric": "cost_usd"}]}
   ```

7. **POST `/projects/{id}/prompts/`** — create a prompt
   ```json
   {"name": "summarize-v1", "content": "Summarize in one sentence:\n\n{{input}}\n\nSummary:"}
   ```

8. **POST `/projects/{id}/runs/`** — **launch the evaluation** (returns HTTP 202)
   ```json
   {"dataset_id": "...", "model_config_id": "...",
    "prompt_template_id": "...", "eval_template_id": "..."}
   ```
   Copy the run `id`.

9. **GET `/projects/{id}/runs/{run_id}`** — **check status** (pending → processing → completed)

10. **GET `/projects/{id}/runs/{run_id}/analytics`** — **see metric scores**

11. **GET `/projects/{id}/runs/{run_id}/export/xlsx`** — **download the Excel report**

---

## Seeing the RAG comparison work

1. **POST `/document-collections/`** — create a collection
   ```json
   {"name": "My Docs"}
   ```

2. **POST `/document-collections/{id}/documents`** — add a document
   ```json
   {"filename": "doc1.txt", "content": "Your document text here..."}
   ```

3. **POST `/projects/{id}/rag-comparison`** — launch the matrix
   ```json
   {"collection_id": "...", "dataset_id": "...",
    "chunk_sizes": [256, 512], "chunk_overlaps": [64],
    "top_ks": [3, 5], "embedding_models": ["BAAI/bge-small-en-v1.5"],
    "llm_model": "claude-haiku-4-5-20251001"}
   ```
   This creates 4 configurations (2 chunk_sizes × 2 top_ks) and launches a run for each.

4. **GET `/projects/{id}/rag-comparison/rank?run_ids=id1,id2,id3,id4`** — **see the ranking**
   with the best config highlighted by composite score.

---

## Generating a report after a run completes

```
GET /api/v1/projects/{project_id}/runs/{run_id}/export/xlsx   → Excel report
GET /api/v1/projects/{project_id}/runs/{run_id}/export/pdf    → PDF report
```

---

## Quick troubleshooting

| Problem | Fix |
|---------|-----|
| PowerShell "cannot be loaded" error | Run: `Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned` |
| `UnicodeEncodeError` in terminal | Set `$env:PYTHONIOENCODING = "utf-8"` before running |
| `docker compose` fails | Make sure Docker Desktop is running |
| Migrations fail | Check PostgreSQL is up: `docker compose ps` |
| `type "plantier" does not exist` | Already fixed in models — restart the server |
| `SET LOCAL` syntax error | Already fixed in database.py — restart the server |
| LLM calls fail (429) | OpenAI quota exhausted — use Anthropic key instead |
| Anthropic 400 "credit balance too low" | Add credits at console.anthropic.com/billing — haiku costs ~$0.0001/judge call |
| Port already in use | Change ports in `docker-compose.yml` |
| Import errors on startup | Activate venv: `.venv\Scripts\Activate.ps1` |
| Want to reset DB | `docker compose down -v` then `docker compose up -d postgres redis` + migrate |

---

## Checklist before sharing with the team

- [ ] `pytest tests/ -q` → **81 passed**
- [ ] `python scripts/see_results.py` → 5 rule-based metrics show correct scores (A≈1.0, C≈low)
- [ ] API health → `{"status":"ok","version":"1.0.0"}`
- [ ] API docs load at http://localhost:8000/api/v1/docs
- [ ] Register → login → create project → create dataset → import rows → create run → HTTP 202
- [ ] Run status eventually → `completed` (requires Celery worker running)
- [ ] XLSX export downloads

Once these pass, the backend is ready to share.
