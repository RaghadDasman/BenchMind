# BenchMind — Backend

LLM Evaluation Platform backend. FastAPI + Celery + PostgreSQL + Redis.

**Stats:** 47 API routes · 40 metric evaluators · 18 database tables · 11 migrations · 230 unit tests passing

---

## What this is

An enterprise-grade backend for benchmarking and comparing LLM performance across
standardized datasets. Supports automated evaluation pipelines, multi-tenant workspace
isolation (PostgreSQL Row-Level Security), RAG configuration comparison, and LLM-generated
evaluation datasets.

---

## Architecture (6 layers)

| Layer | Technology |
|-------|------------|
| API Gateway | FastAPI (async), JWT auth, RBAC, request tracing |
| Business Logic | LangChain (LLM gateway), LlamaIndex (RAG), reporting services |
| Evaluation Engine | Celery workers, 26 evaluators, concurrency control |
| Data Layer | PostgreSQL 16 + Row-Level Security, Redis 7 |
| External | OpenAI, Anthropic, HuggingFace, Ollama |

---

## Setup

### 1. Install dependencies

```bash
cd backend
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

### 2. Configure environment

```bash
cp .env.example .env
# Edit .env — set SECRET_KEY, OPENAI_API_KEY, ANTHROPIC_API_KEY
```

### 3. Start services with Docker Compose

```bash
docker compose up -d          # starts postgres, redis, api, worker, flower
```

This launches:
- **API** — http://localhost:8000 (docs at /api/v1/docs)
- **Flower** — http://localhost:5555 (Celery monitoring)
- **PostgreSQL** — localhost:55432
- **Redis** — localhost:6379

### 4. Run database migrations

```bash
alembic upgrade head          # applies 0001 → 0002 → 0003 → 0004
```

### 5. (Optional) Run without Docker

```bash
# Terminal 1 — API
uvicorn app.main:app --reload --port 8000

# Terminal 2 — Celery worker
celery -A app.workers.celery_app worker --loglevel=info

# Terminal 3 — Flower (optional)
celery -A app.workers.celery_app flower
```

---

## Running tests

```bash
pytest tests/ -q              # expect: 81 passed
```

---

## Key directories

```
app/
├── main.py                  FastAPI app + router mounting
├── config.py                Settings (pydantic-settings)
├── database.py              Async SQLAlchemy engine + RLS session
├── models/__init__.py       18 ORM models
├── schemas/__init__.py      Pydantic request/response models
├── routers/                 14 API routers
│   ├── auth.py              JWT register/login/refresh
│   ├── datasets.py          CRUD + import + LLM generation
│   ├── prompts.py           Versioned prompt templates
│   ├── model_configs.py     Multi-provider model configs
│   ├── eval_templates.py    Reusable metric bundles
│   ├── evaluations.py       Run lifecycle + analytics
│   ├── rag.py               Document collections + RAG comparison + ranking
│   ├── exports.py           XLSX / PDF / JSONL exports
│   ├── reports.py           CSV / plots / prompt-suggestions
│   └── ws.py                WebSocket live progress
├── evaluators/              40 metric evaluators
│   ├── registry.py          Central registry + plugin auto-loader
│   ├── relevance.py         faithfulness, relevance, groundedness
│   ├── toxicity.py          toxicity, safety
│   ├── coherence.py         coherence
│   ├── efficiency.py        latency, cost, token efficiency
│   ├── rag_evaluators.py    RAG triad
│   └── multi_turn.py        multi-turn coherence/consistency
├── services/
│   ├── langchain_service.py Unified LLM gateway (OpenAI/Anthropic/Ollama)
│   ├── rag_service.py       LlamaIndex RAG retrieval
│   ├── dataset_generation.py LLM-generated datasets
│   ├── reporting_service.py Aggregation + plots
│   ├── xlsx_export.py       Excel workbook export
│   └── pdf_report.py        PDF report export
├── workers/
│   ├── celery_app.py        Celery configuration
│   └── tasks.py             Evaluation pipeline task
├── middleware/
│   ├── auth.py              JWT + RLS dependency
│   └── tracing.py           Request correlation IDs
└── plugins/                 Custom metric plugins (auto-loaded)

alembic/versions/            11 database migrations
data/uploads/                7 benchmark datasets (578 rows)
data/sample_results/         Sample benchmark comparison data
tests/                       Unit tests (230 passing)
```

---

## Datasets included (578 rows)

| Dataset | Task type | Rows |
|---------|-----------|------|
| HotpotQA (distractor) | RAG / Multi-hop QA | 100 |
| HotpotQA (fullwiki) | RAG / Multi-hop QA | 100 |
| XSum | Summarization | 100 |
| HHH (harmless/helpful/honest) | Instruction following | 178 |
| HH-RLHF | Safety / Preference | 100 |

For Open QA, use the **LLM-generated dataset** endpoint (`POST /datasets/generate`).

---

## API quick reference

```
POST /api/v1/auth/register              Create account + workspace
POST /api/v1/auth/login                 Get JWT tokens
POST /api/v1/projects/                  Create project
POST /api/v1/projects/{id}/datasets/    Create dataset
POST   .../datasets/{id}/import/json    Import JSON dataset
POST   .../datasets/generate            Generate dataset with LLM
POST   .../datasets/generate-from-docs  Generate RAG dataset from documents
POST /api/v1/model-configs/             Configure a model
POST /api/v1/eval-templates/            Define metric bundle
POST /api/v1/projects/{id}/runs/        Launch evaluation run
GET    .../runs/{id}/progress           Live progress
GET    .../analytics/comparison         Multi-run comparison
POST /api/v1/projects/{id}/rag-comparison   RAG config matrix
GET    .../rag-comparison/rank          Rank RAG configs
GET    .../runs/{id}/export/xlsx        Excel report
GET    .../runs/{id}/export/pdf         PDF report
GET    .../runs/{id}/export/finetune    Fine-tuning JSONL
```

---

## Cost optimization

- Claude Haiku as LLM-judge: ~$0.00025/1k tokens (20× cheaper than GPT-4o)
- Rule-based metrics (ROUGE, F1, exact_match): free
- Ollama for local inference: $0
- Full demo benchmark (3 models × 3 datasets × 100 rows): ~$0.11
