# BenchMind — Full Testing & Verification Guide (from scratch)

A step-by-step walkthrough to run and verify **every component** yourself.
Each step lists: the **command**, **what you'll see**, and the **file(s)** it exercises.

> Platform: Windows + PowerShell. Project root for all commands:
> `C:\Users\اشواق\OneDrive\سطح المكتب\benchmind-backend\backend`

---

## ⚙️ Setup — open 3 PowerShell windows

You'll use three terminals: **(A) API server**, **(B) Celery worker**, **(C) commands/scripts**.
In **each** window, run:

```powershell
cd "C:\Users\اشواق\OneDrive\سطح المكتب\benchmind-backend\backend"
.venv\Scripts\Activate.ps1
```

> If you get an execution-policy error:
> `Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned` then retry.

---

## 🟢 Phase 1 — Quick check, NO database (~1 min)

Proves the metric + dataset logic is sound without any setup.

### 1.1 Smoke test
```powershell
$env:PYTHONPATH="."; $env:PYTHONIOENCODING="utf-8"
python scripts/see_results.py
```
**You'll see:** 7 benchmark datasets with row counts · 5 rule-based metrics with scores
(exact_match=1.0 for a match, lower for partial) · LLM-judge status · RAG service load · a sample comparison table.
**Files:** `app/evaluators/*`, `app/ingestion/*`, `app/services/rag_service.py`

### 1.2 Unit tests (284 total)
```powershell
pytest tests/ -q
pytest tests/test_metric_trust.py tests/test_recommendation.py tests/test_regression_gate.py -v
```
**You'll see:** `284 passed` overall; the trust-gating / recommendation / regression-gate
suites each `PASSED`.
**Files:** `app/services/metric_trust.py`, `recommendation.py`, `regression_gate.py`,
`app/evaluators/*`

---

## 🐳 Phase 2 — Start infrastructure (Postgres + Redis)

**Window (C):**
```powershell
docker compose up -d postgres redis
docker ps
```
**You'll see:** `postgres` and `redis` containers, both **(healthy)**.
**File:** `docker-compose.yml`

---

## 🗃️ Phase 3 — Apply migrations (create/update tables)

**Window (C):**
```powershell
$env:PYTHONPATH="."; python -m alembic upgrade head
```
**You'll see:** the migrations apply up to the head, ending `Running upgrade 0011 -> 0012`.

Verify everything applied:
```powershell
docker exec backend-postgres-1 psql -U benchmind -d benchmind -c "\dt"
docker exec backend-postgres-1 psql -U benchmind -d benchmind -c "SELECT version_num FROM alembic_version;"
```
**You'll see:** 18 tables + `version_num = 0012`.
**Files:** `alembic/versions/0012_*.py` (head — `baseline_run_id`), `app/models/__init__.py`

---

## 🚀 Phase 4 — Start the API and the worker

**Window (A) — API server:**
```powershell
$env:PYTHONPATH="."; $env:PYTHONIOENCODING="utf-8"
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```
**You'll see:** `Application startup complete` + `Uvicorn running on http://127.0.0.1:8000`.

**Window (B) — Celery worker** (`--pool=solo` is required on Windows):
```powershell
.\scripts\start_celery_worker.ps1
```
**You'll see:** `Connected to redis://...` then `celery@... ready.`
**Files:** `app/main.py`, `app/workers/celery_app.py`, `app/workers/tasks.py`

Verify the worker process before running RAG comparisons:
```powershell
.\scripts\check_celery_workers.ps1
```

Quick check (Window C):
```powershell
curl http://127.0.0.1:8000/api/v1/health
```
**You'll see:** `{"status":"ok","version":"1.0.0"}`

---

## 🔍 Phase 5 — Explore every component via Swagger

Open in your browser:
```
http://127.0.0.1:8000/api/v1/docs
```
Try these in order (each maps to a router/file). After `register`, click **Authorize** and paste the `access_token`.

| Component | In Swagger | File |
|---|---|---|
| Register / login | `POST /auth/register` → Authorize | `routers/auth.py` |
| Project | `POST /projects` | `routers/projects.py` |
| Dataset + import | `POST /datasets` → `import/json` | `routers/datasets.py` |
| **Dataset versioning** 🆕 | `POST /datasets/{id}/versions` | `routers/datasets.py` |
| Prompts + versions | `POST /prompts` + `/versions` | `routers/prompts.py` |
| **Model config + seed** 🆕 | `POST /model-configs` (add `"seed": 42`) | `routers/model_configs.py` |
| **Model config versioning** 🆕 | `POST /model-configs/{id}/versions` | `routers/model_configs.py` |
| Eval template | `POST /eval-templates` | `routers/eval_templates.py` |
| Run + progress + analytics | `POST /runs` → `/progress` → `/analytics` | `routers/evaluations.py` |
| Reports / export | `/report/csv`, `/export/xlsx`, `/export/pdf`, `/report/plots` | `routers/reports.py`, `exports.py` |
| Model comparison | `/analytics/comparison` | `routers/reports.py` |
| **Best-config recommendation** 🆕 | `/analytics/recommendation` | `routers/reports.py` |
| **Regression gate** 🆕 | `/analytics/regression?candidate_run_id=&baseline_run_id=` | `routers/reports.py` |
| **Traces (observability)** 🆕 | `/runs/{id}/traces` | `routers/reports.py` |
| **Fine-tune / preference export** 🆕 | `/runs/{id}/export/finetune`, `/export/preference` | `routers/reports.py` |
| Experiments (W&B-style) | `/experiments` | `routers/evaluations.py` |
| RAG | `rag` router | `routers/rag.py` |

> Tip: set `"model_name": "mock"` in `POST /model-configs` to run evaluations **free and with no API key**.

---

## 🧪 Phase 6 — Drive the full flow automatically (scripts)

### 6.1 New features (most important) — uses mock provider, no API key
**Window (C):**
```powershell
$env:PYTHONPATH="."; python scripts/e2e_new_features.py
```
**You'll see (9 steps):** seed persisted ✓ · model config v2 ✓ · dataset v2 ✓ · run completes ✓ · and finally:
```
classification_accuracy  mean=0.500
classification_macro_f1  value=0.222
*** ALL NEW FEATURES VERIFIED END-TO-END ***
```
**Verifies:** seed + versioning + classification + **macro-F1 in the report** + the full pipeline.

> Why 0.500 / 0.222: the test data is crafted so the result is known in advance —
> golds `[mock, mock, positive, negative]`, predictions all `mock` → accuracy 2/4 = 0.50;
> macro-F1 = (F1_mock 0.667 + F1_positive 0 + F1_negative 0) / 3 = 0.222. Math checks out.

### 6.2 General full pipeline (needs GROQ_API_KEY in `.env`)
```powershell
python scripts/e2e_demo.py
```
**You'll see:** register → project → dataset (XSum) → import → model (Groq) → template → prompt → run → polling → analytics.
> Free Groq key: console.groq.com. Without a key, use 6.1 (mock).

### 6.3 Broader checks
```powershell
python scripts/full_verification.py
python scripts/demo_rag_and_llm_judge.py
```

### 6.4 Real client benchmark + retrieval evaluation 🆕 (needs GROQ/OpenAI key)
```powershell
python make_client_results.py        # 100-sample model benchmark → client_results/
python eval_retrieval.py             # model-free retrieval quality (recall@k / hit@k / full@k)
python eval_rag_strategies.py        # pick best retrieval strategy by ANSWER accuracy
```
**You'll see:** run CSVs + `analytics.json` + 6 charts (via `make_pro_charts.py`); a
retrieval recall@k table (`retrieval_eval.json`); and the winning strategy — **top-3**
(`rag_strategies.json`). These regenerate the deliverables in `client_results/`.
**Verifies:** trust-aware recommendation, model benchmarking, and the two-stage RAG
methodology (model vs retriever) — see `EVALUATION_NOTES.md` §7–§10.

---

## 🔐 Phase 7 — CI/CD eval gate 🆕

Take a `PROJECT_ID` and `RUN_ID` from Phase 6, then:
```powershell
python -m cli.main login your@email.com          # or reuse a Swagger token
python -m cli.main gate <PROJECT_ID> <RUN_ID> --thresholds gate_thresholds.json
```
**You'll see:** a check/actual/threshold/result table, then:
- Pass → `✓ Gate PASSED` (exit code 0)
- Fail → `✗ Gate FAILED` + reasons (exit code 1)
**Files:** `cli/main.py` (gate command), `gate_thresholds.json`, `.github/workflows/eval-gate.yml`

---

## 📊 Phase 8 — Export reports (real files)

```powershell
python -m cli.main results show   <PROJECT_ID> <RUN_ID>
python -m cli.main results export <PROJECT_ID> <RUN_ID> --format xlsx  -o report.xlsx
python -m cli.main results export <PROJECT_ID> <RUN_ID> --format pdf   -o report.pdf
python -m cli.main results export <PROJECT_ID> <RUN_ID> --format plots -o plots.zip
```
**You'll see:** `report.xlsx` / `report.pdf` / `plots.zip` written to disk + a metrics table in the terminal.
**Files:** `services/reporting_service.py`, `pdf_report.py`, `xlsx_export.py`

---

## 🛑 Phase 9 — Shutdown

- API and worker windows: press **Ctrl+C** in each.
- Stop Docker (optional):
```powershell
docker compose down        # stop containers (keeps data)
# docker compose down -v   # stop + wipe data (fully clean start)
```

---

## ✅ Requirement coverage map

| SDA requirement | Verify in |
|---|---|
| Dataset management + task types | Phase 5 (datasets) |
| Metrics engine (40 metrics, 4 methods) | Phase 1 + 6 |
| Classification + macro-F1 🆕 | Phase 6.1 |
| Seed reproducibility 🆕 | Phase 6.1 |
| Versioning (dataset / model) 🆕 | Phase 6.1 + Swagger |
| Pipeline + multi-model | Phase 6 |
| Reporting + comparison | Phase 8 |
| **Best-config recommendation** 🆕 | Phase 5 (`/analytics/recommendation`) + 6.4 |
| **Regression gate (trust-aware)** 🆕 | Phase 5 (`/analytics/regression`) + `scripts/regression_gate.py` |
| **Metric trust gating** 🆕 | enforced — Phase 1.2 (`test_metric_trust.py`) |
| **RAG retrieval evaluation** 🆕 | Phase 6.4 (`eval_retrieval.py`) |
| CI/CD gate 🆕 | Phase 7 |
| Tool/Agent evaluation 🆕 | Phase 1.2 (unit tests) |

---

## 🧯 Troubleshooting

| Symptom | Fix |
|---|---|
| `slowapi` ModuleNotFound in Docker `api` container | The bundled image is stale. Either run the API from the host venv (Phase 4), or rebuild: `docker compose build api worker` |
| Worker hangs / no tasks on Windows | Make sure you used `--pool=solo` |
| `alembic upgrade` connection refused | Postgres not up yet — rerun Phase 2 and wait for `(healthy)` |
| Run stuck at `pending` | The worker (Window B) isn't running |
| LLM-judge metrics are NULL / "mock" | No judge API key set — add `GROQ_API_KEY` (free, or OpenAI/Anthropic) to `.env`. A failed judge call returns NULL (excluded from aggregates), not a fake 0.5 |
| Port 8000 already in use | `Get-NetTCPConnection -LocalPort 8000 -State Listen | %{ Stop-Process -Id $_.OwningProcess -Force }` |
