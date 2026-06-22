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
# Backend (API + worker + Postgres + Redis)
cd backend
docker compose up -d
alembic upgrade head

# Frontend (Streamlit) — in a separate, isolated venv
cd ../frontend
pip install -r requirements.txt
streamlit run streamlit_app.py
```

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
