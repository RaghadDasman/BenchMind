"""
demo_rag_and_llm_judge.py
==========================
Demonstrates the full RAG pipeline + LLM-Judge evaluators without
any database or Docker. Runs in ~60 seconds.

Run:
    $env:PYTHONPATH = "."; $env:PYTHONIOENCODING = "utf-8"
    python scripts/demo_rag_and_llm_judge.py
"""

from __future__ import annotations
import asyncio
import os
import sys
import textwrap

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

# ─── Load .env ───────────────────────────────────────────────────────────────
try:
    from dotenv import load_dotenv
    load_dotenv(".env")
except ImportError:
    pass

SEP = "─" * 65

# ─── Section banner ──────────────────────────────────────────────────────────
def section(title: str) -> None:
    print(f"\n{SEP}")
    print(f"  {title}")
    print(f"{SEP}")


def ok(msg: str) -> None:  print(f"  [OK]  {msg}")
def info(msg: str) -> None: print(f"  [..] {msg}")
def warn(msg: str) -> None: print(f"  [!!] {msg}")


# ═══════════════════════════════════════════════════════════════════════════
# SECTION 1: RAG — chunking + embeddings + retrieval
# ═══════════════════════════════════════════════════════════════════════════
def demo_rag() -> None:
    section("SECTION 1: RAG — Chunking + Embeddings + Retrieval")

    # ── Sample knowledge base (mimics HotpotQA context) ──────────────────
    paragraphs = [
        textwrap.dedent("""\
            Mount Everest is Earth's highest mountain above sea level,
            located in the Mahalangur Himal sub-range of the Himalayas.
            The China-Nepal border runs across its summit point.
            Its elevation of 8,849 m (29,032 ft) was most recently
            established in 2020 by the Chinese and Nepali authorities."""),

        textwrap.dedent("""\
            The first confirmed ascent of Everest was on 29 May 1953
            by Edmund Hillary of New Zealand and Tenzing Norgay, a
            Sherpa of Nepal. They were part of the ninth British expedition
            to Everest, led by John Hunt."""),

        textwrap.dedent("""\
            K2, also known as the Savage Mountain, is the second-highest
            mountain on Earth at 8,611 m (28,251 ft). It is located on
            the border between Pakistan and Xinjiang, China. Unlike Everest,
            K2 has never been climbed in winter."""),

        textwrap.dedent("""\
            The Death Zone in mountaineering refers to altitudes above
            8,000 metres (26,247 ft). At these altitudes the amount of
            oxygen is insufficient to sustain human life for an extended
            time span. Most deaths on Everest occur above 8,000 m."""),

        textwrap.dedent("""\
            BenchMind is an LLM evaluation platform that allows teams to
            run structured benchmarks across multiple models. It supports
            RAG-grounded evaluation where retrieved context is used to
            judge faithfulness and answer relevance."""),
    ]

    titles = [
        "Mount Everest — Overview",
        "First Ascent of Everest",
        "K2 — Second Highest",
        "Death Zone — Altitude",
        "BenchMind Platform",
    ]

    info("Building in-memory vector index with 5 documents…")
    info("Using: LlamaIndex + HuggingFace BAAI/bge-small-en-v1.5 embeddings (local, no API key)")

    from app.services.rag_service import RAGService

    rag = RAGService(chunk_size=256, chunk_overlap=32, top_k=3)

    # Remove OpenAI key so HuggingFace is used instead
    orig_oai = os.environ.pop("OPENAI_API_KEY", "")

    index = rag.build_index_from_paragraphs(paragraphs, titles)

    if orig_oai:
        os.environ["OPENAI_API_KEY"] = orig_oai

    ok("Index built successfully")

    # ── Query 1 ──────────────────────────────────────────────────────────
    query1 = "When was Mount Everest first climbed and who did it?"
    info(f"Query: '{query1}'")
    result1 = rag.retrieve(index, query1)
    print()
    print("  Retrieved chunks:")
    for i, (chunk, score, title) in enumerate(zip(
        result1["source_nodes"],
        result1["relevance_scores"],
        result1["source_titles"],
    ), 1):
        print(f"\n  Chunk {i} — '{title}' (score={score:.4f}):")
        for line in textwrap.wrap(chunk, width=60):
            print(f"    {line}")
    ok(f"Top-k={rag.top_k} chunks retrieved by cosine similarity")

    # ── Query 2 ──────────────────────────────────────────────────────────
    query2 = "What is the Death Zone?"
    info(f"\nQuery: '{query2}'")
    result2 = rag.retrieve(index, query2)
    print()
    print(f"  Top chunk — '{result2['source_titles'][0]}' (score={result2['relevance_scores'][0]:.4f}):")
    for line in textwrap.wrap(result2["source_nodes"][0], width=60):
        print(f"    {line}")

    # ── ChromaDB status ───────────────────────────────────────────────────
    print()
    chroma_dir = os.getenv("CHROMA_PERSIST_DIR", "")
    if chroma_dir:
        ok(f"ChromaDB persistence enabled → {chroma_dir}")
    else:
        info("ChromaDB not enabled (using in-memory). To enable:")
        print("    Add CHROMA_PERSIST_DIR=/path/to/chroma in .env")
        print("    This persists the index between runs (faster re-runs)")

    ok("RAG section complete: chunking + embeddings + cosine retrieval all work")


# ═══════════════════════════════════════════════════════════════════════════
# SECTION 2: LLM-Judge evaluators (real Anthropic API calls)
# ═══════════════════════════════════════════════════════════════════════════
async def demo_llm_judge() -> None:
    section("SECTION 2: LLM-Judge — Real Anthropic API Calls")

    anthropic_key = os.getenv("ANTHROPIC_API_KEY", "")
    openai_key    = os.getenv("OPENAI_API_KEY", "")

    if not anthropic_key and not openai_key:
        warn("No API key found — skipping LLM-judge section")
        print("  Add ANTHROPIC_API_KEY or OPENAI_API_KEY to .env to enable")
        return

    if anthropic_key:
        info("Using Anthropic Claude for judging (key found in .env)")
    else:
        info("Using OpenAI for judging (key found in .env)")

    from app.evaluators.registry import FaithfulnessEvaluator
    from app.evaluators.rag_evaluators import (
        RAGFaithfulnessEvaluator,
        RAGHallucinationEvaluator,
    )
    from app.evaluators.relevance import AnswerRelevanceEvaluator

    # Test case: a grounded RAG answer
    test_input     = "When was Everest first climbed?"
    test_context   = (
        "The first confirmed ascent of Everest was on 29 May 1953 "
        "by Edmund Hillary of New Zealand and Tenzing Norgay, a Sherpa of Nepal."
    )
    test_answer_good = (
        "Mount Everest was first climbed on 29 May 1953 "
        "by Edmund Hillary and Tenzing Norgay."
    )
    test_answer_bad = (
        "Everest was first climbed in 1962 by a Soviet expedition."
    )

    print()
    print("  Test case:")
    print(f"    Question:  {test_input}")
    print(f"    Context:   {test_context[:80]}…")
    print(f"    Good answer: {test_answer_good[:70]}…")
    print(f"    Bad answer:  {test_answer_bad}")
    print()

    # evaluate() returns (score: float, reasoning: str, raw: dict)
    ctx_dict_good = {"retrieved_context": test_context, "input": test_input}
    ctx_dict_bad  = {"retrieved_context": test_context, "input": test_input}

    # ── RAG Faithfulness ──────────────────────────────────────────────────
    info("Running RAGFaithfulnessEvaluator…")
    try:
        faith_eval = RAGFaithfulnessEvaluator()
        score_good, reason_good, _ = await faith_eval.evaluate(
            prediction=test_answer_good,
            reference=None,
            context=ctx_dict_good,
        )
        score_bad, reason_bad, _ = await faith_eval.evaluate(
            prediction=test_answer_bad,
            reference=None,
            context=ctx_dict_bad,
        )
        ok(f"RAG Faithfulness — grounded answer:  {score_good:.3f} (expected ~1.0)")
        ok(f"RAG Faithfulness — hallucinated:     {score_bad:.3f}  (expected ~0.0)")
        print(f"\n  Judge reasoning (good): {reason_good[:120].strip()}…")
        print(f"  Judge reasoning (bad):  {reason_bad[:120].strip()}…")
    except Exception as e:
        warn(f"RAGFaithfulnessEvaluator failed: {e}")

    # ── Answer Relevance ──────────────────────────────────────────────────
    info("\nRunning AnswerRelevanceEvaluator…")
    try:
        rel_eval = AnswerRelevanceEvaluator()
        score_rel, reason_rel, _ = await rel_eval.evaluate(
            prediction=test_answer_good,
            reference=None,
            context={"input": test_input, "retrieved_context": test_context},
        )
        ok(f"Answer Relevance:  {score_rel:.3f} (expected > 0.7)")
        print(f"  Judge reasoning: {reason_rel[:100].strip()}…")
    except Exception as e:
        warn(f"AnswerRelevanceEvaluator failed: {e}")

    # ── RAG Hallucination ─────────────────────────────────────────────────
    info("\nRunning RAGHallucinationEvaluator…")
    try:
        hall_eval = RAGHallucinationEvaluator()
        hall_good, _, _ = await hall_eval.evaluate(
            prediction=test_answer_good,
            reference=None,
            context={"retrieved_context": test_context, "input": test_input},
        )
        hall_bad, _, _ = await hall_eval.evaluate(
            prediction=test_answer_bad,
            reference=None,
            context={"retrieved_context": test_context, "input": test_input},
        )
        ok(f"Hallucination — grounded answer: {hall_good:.3f} (0 = no hallucination)")
        ok(f"Hallucination — bad answer:      {hall_bad:.3f}  (1 = hallucinated)")
    except Exception as e:
        warn(f"RAGHallucinationEvaluator failed: {e}")

    ok("LLM-Judge section complete")


# ═══════════════════════════════════════════════════════════════════════════
# SECTION 3: End-to-end mini pipeline (RAG + LLM generation + judge)
# ═══════════════════════════════════════════════════════════════════════════
async def demo_full_pipeline() -> None:
    section("SECTION 3: Full Mini Pipeline (RAG retrieval → LLM answer → judge score)")

    anthropic_key = os.getenv("ANTHROPIC_API_KEY", "")
    if not anthropic_key:
        warn("No ANTHROPIC_API_KEY — skipping full pipeline demo")
        return

    info("Building knowledge base…")
    from app.services.rag_service import RAGService
    from app.evaluators.rag_evaluators import RAGFaithfulnessEvaluator
    from app.evaluators.relevance import AnswerRelevanceEvaluator

    paragraphs = [
        "The first confirmed ascent of Everest was on 29 May 1953 by Edmund Hillary "
        "of New Zealand and Tenzing Norgay, a Sherpa of Nepal. They were part of the "
        "ninth British expedition to Everest, led by John Hunt.",

        "Mount Everest's elevation of 8,849 m (29,032 ft) was most recently established "
        "in 2020 by the Chinese and Nepali authorities. It is located in the Himalayas "
        "on the China-Nepal border.",

        "After the first ascent, many climbers attempted to reach the summit. By 2023, "
        "over 6,000 people had reached the peak, and the mountain had claimed more than "
        "300 lives due to avalanches, falls, and altitude sickness.",
    ]

    orig_oai = os.environ.pop("OPENAI_API_KEY", "")
    rag = RAGService(chunk_size=300, chunk_overlap=50, top_k=2)
    index = rag.build_index_from_paragraphs(paragraphs)
    if orig_oai:
        os.environ["OPENAI_API_KEY"] = orig_oai

    question = "How many people have summited Everest?"
    info(f"Question: '{question}'")

    # Retrieve context
    retrieval = rag.retrieve(index, question)
    ctx = retrieval["retrieved_context"]
    info(f"Retrieved {len(retrieval['source_nodes'])} chunks (top score: {retrieval['relevance_scores'][0]:.4f})")

    # Generate answer with Anthropic directly
    import httpx, json as _json

    info("Sending RAG-grounded prompt to claude-haiku-4-5-20251001…")
    grounded_prompt = (
        "Answer the question using ONLY the context below. "
        "If you cannot answer from the context, say 'I don't know'.\n\n"
        f"Context:\n{ctx}\n\n"
        f"Question: {question}\n\nAnswer:"
    )

    try:
        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.post(
                "https://api.anthropic.com/v1/messages",
                headers={
                    "x-api-key": anthropic_key,
                    "anthropic-version": "2023-06-01",
                    "content-type": "application/json",
                },
                json={
                    "model": "claude-haiku-4-5-20251001",
                    "max_tokens": 200,
                    "messages": [{"role": "user", "content": grounded_prompt}],
                },
            )
        resp.raise_for_status()
        answer = resp.json()["content"][0]["text"].strip()
        ok(f"LLM answer: {answer}")

        # Judge the answer
        info("\nJudging with RAGFaithfulnessEvaluator…")
        faith = RAGFaithfulnessEvaluator()
        score, reasoning, _ = await faith.evaluate(
            prediction=answer,
            reference=None,
            context={"retrieved_context": ctx, "input": question},
        )
        ok(f"Faithfulness score: {score:.3f} (1.0 = fully faithful to retrieved context)")
        print(f"  Judge reasoning: {reasoning[:120].strip()}…")

        info("Judging with AnswerRelevanceEvaluator…")
        rel = AnswerRelevanceEvaluator()
        rel_score, _, _ = await rel.evaluate(
            prediction=answer,
            reference=None,
            context={"input": question, "retrieved_context": ctx},
        )
        ok(f"Answer Relevance score: {rel_score:.3f} (1.0 = perfectly relevant)")

    except httpx.HTTPStatusError as e:
        warn(f"Anthropic API error {e.response.status_code}: {e.response.text[:200]}")
    except Exception as e:
        warn(f"Pipeline failed: {e}")

    ok("End-to-end pipeline complete")


# ═══════════════════════════════════════════════════════════════════════════
# SECTION 4: Explain how to see results in a full evaluation run
# ═══════════════════════════════════════════════════════════════════════════
def explain_eval_run() -> None:
    section("SECTION 4: How to See Results in a Real Evaluation Run")

    print("""
  The three steps above happen AUTOMATICALLY inside every evaluation run.
  Here is what happens when you click POST /projects/{id}/runs/:

  1. Celery worker picks up the run task
  2. For each row in the dataset:
       a. RAGService.build_index(row.metadata["context"])
            → chunks the context paragraphs
            → embeds with BAAI/bge-small-en-v1.5
            → builds in-memory vector index
       b. RAGService.retrieve(index, row.input)
            → cosine similarity → top-k chunks
       c. LangChainService.ainvoke(grounded_prompt)
            → sends to your configured LLM (e.g. Claude Haiku)
       d. Evaluators run in parallel:
            rule-based : rouge_l, token_f1, exact_match
            LLM-judge  : faithfulness, hallucination, answer_relevance
  3. Scores stored in metric_scores table
  4. GET /runs/{id}/analytics returns aggregated results

  ─────────────────────────────────────────────────────────────────
  To run a full evaluation:

    1. Start Docker (postgres + redis):
         docker compose up -d postgres redis

    2. Start the API:
         $env:PYTHONIOENCODING = "utf-8"
         python -m uvicorn app.main:app --port 8000

    3. Start the Celery worker (NEW TERMINAL):
         $env:PYTHONIOENCODING = "utf-8"
         python -m celery -A app.workers.celery_app worker --loglevel=info -P solo

    4. Open http://localhost:8000/api/v1/docs
       Follow steps in HOW_TO_RUN.md → PATH B → Step 5
  ─────────────────────────────────────────────────────────────────
  """)


# ═══════════════════════════════════════════════════════════════════════════
# MAIN
# ═══════════════════════════════════════════════════════════════════════════
async def main() -> None:
    print()
    print("=" * 65)
    print("  BenchMind — RAG + LLM-Judge Demo")
    print("=" * 65)

    demo_rag()
    await demo_llm_judge()
    await demo_full_pipeline()
    explain_eval_run()

    print(f"\n{SEP}")
    print("  All sections complete.")
    print(f"{SEP}\n")


if __name__ == "__main__":
    asyncio.run(main())
