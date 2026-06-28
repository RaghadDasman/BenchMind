# BenchMind — LLM Evaluation Platform

![tests](https://img.shields.io/badge/tests-302%20passing-brightgreen)
![python](https://img.shields.io/badge/python-3.11%2B-blue)
![framework](https://img.shields.io/badge/FastAPI-async-009688)
![ui](https://img.shields.io/badge/Streamlit-UI-FF4B4B)
![db](https://img.shields.io/badge/PostgreSQL-16%20%2B%20RLS-336791)

An evaluation-first platform to **benchmark, compare, and optimize** LLM systems across
quality, cost, and latency — covering metric design, automated evaluation pipelines,
multi-model benchmarking, RAG evaluation, reporting, and an optimization/fine-tuning loop.

## Repository structure

```
BenchMind/
├── backend/     FastAPI + Celery + PostgreSQL evaluation engine, metrics, API, CLI
└── frontend/    Streamlit dashboard (bilingual AR/EN) — auth, runs, RAG, reporting
```

- **[backend/](backend/)** — the core platform. See **[backend/README.md](backend/README.md)** for
  full setup, architecture, API reference, and the 302-test suite.
- **[frontend/](frontend/)** — the Streamlit UI. See **[frontend/README.md](frontend/README.md)**.

## Quick start

```bash
cd backend
cp .env.example .env          # then set SECRET_KEY (openssl rand -hex 64)

# 1) Infra: Postgres + Redis via Docker
docker compose up -d postgres redis
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
alembic upgrade head

# 2) API  (terminal 1)
uvicorn app.main:app --port 8000

# 3) Worker (terminal 2)  — Windows MUST use --pool=solo, and run exactly ONE worker
celery -A app.workers.celery_app worker --pool=solo

# 4) Frontend (terminal 3) — separate, isolated venv (Streamlit deps conflict with the backend)
cd ../frontend
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
streamlit run streamlit_app.py
```

**Windows notes:** activate venvs with `.venv\Scripts\activate` (not `source`); the
Celery worker **must** use `--pool=solo` and you should run **only one** worker
(billiard otherwise spawns a base-Python child that lacks the venv's packages).
Open the UI at **http://localhost:8501** and the API docs at **http://localhost:8000/api/v1/docs**.

## What it does

- **Metrics engine** — 41 evaluators: faithfulness, relevance, hallucination, coherence,
  toxicity, RAG triad, latency/cost, plus deterministic ROUGE/F1/exact-match.
- **Trust-gated decisions** — only calibrated/deterministic metrics drive "which model is best"
  and the CI regression gate; uncalibrated LLM-judge metrics are report-only.
- **Multi-model benchmarking** — OpenAI, Anthropic, Groq, Ollama, HuggingFace, + a $0 mock provider.
- **RAG evaluation** — document collections, chunking/retrieval config matrix, ranking.
- **Reporting** — comparison tables, XLSX/PDF/CSV exports, plots, per-row traces.
- **Optimization loop** — prompt iteration + fine-tuning (SFT/DPO) dataset export.

## License

[MIT](LICENSE) © 2026 Ashwaq N. Alshahrani, Raghad Anwar, and Raghad Al-Subaie
