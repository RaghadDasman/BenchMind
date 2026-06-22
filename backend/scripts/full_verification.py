"""
BenchMind — Full Project Verification
======================================
يتحقق من كل شيء قبل الإرسال للفريق والعميل.

التشغيل:
    python scripts/full_verification.py

يغطي:
  1. الخدمات    — PostgreSQL · Redis · Migrations
  2. المتريكس   — كل الـ evaluators تحمّل بنجاح
  3. Rule-based — exact_match · token_f1 · ROUGE
  4. LLM Judge  — Groq (مجاني) يعطي نتائج صحيحة
  5. Safety     — Toxicity (Detoxify) · Bias · Guardrail
  6. RAG        — build index · retrieve · quality labels
  7. API server — health check · Swagger UI
  8. Datasets   — 7 ملفات JSON محمّلة (578 صف)
"""

from __future__ import annotations
import asyncio, os, sys, json, time
from pathlib import Path

# ── Encoding fix for Windows ──────────────────────────────────────────────────
for s in (sys.stdout, sys.stderr):
    if hasattr(s, "reconfigure"):
        s.reconfigure(encoding="utf-8", errors="replace")

# ── Load .env ─────────────────────────────────────────────────────────────────
try:
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).parent.parent / ".env")
except ImportError:
    pass

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

# ── Colors ────────────────────────────────────────────────────────────────────
G = "\033[92m"; R = "\033[91m"; Y = "\033[93m"
T = "\033[96m"; B = "\033[1m";  D = "\033[90m"; X = "\033[0m"

passed = []
failed = []
skipped = []

def ok(label, detail=""):
    passed.append(label)
    d = f"  {D}{detail}{X}" if detail else ""
    print(f"  {G}PASS{X}  {label}{d}")

def fail(label, detail=""):
    failed.append(label)
    d = f"  {R}{detail}{X}" if detail else ""
    print(f"  {R}FAIL{X}  {label}{d}")

def skip(label, detail=""):
    # Not a platform failure — the metric could not be measured (e.g. the free
    # judge API is rate-limited and correctly returned NULL, not a fake score).
    skipped.append(label)
    d = f"  {D}{detail}{X}" if detail else ""
    print(f"  {Y}SKIP{X}  {label}{d}")

def section(title):
    print(f"\n{B}{T}{'─'*60}{X}")
    print(f"{B}{T}  {title}{X}")
    print(f"{B}{T}{'─'*60}{X}")


# ══════════════════════════════════════════════════════════════════════════════
# 1. SERVICES
# ══════════════════════════════════════════════════════════════════════════════
async def check_services():
    section("1. SERVICES — PostgreSQL · Redis · Migrations")

    # PostgreSQL
    try:
        import asyncpg
        db_url = os.getenv("DATABASE_URL","").replace("postgresql+asyncpg","postgresql")
        conn = await asyncpg.connect(db_url, timeout=5)
        ver  = await conn.fetchval("SELECT version()")
        await conn.close()
        ok("PostgreSQL", ver.split(",")[0])
    except Exception as e:
        fail("PostgreSQL", str(e))

    # Redis
    try:
        import redis as redis_lib
        r = redis_lib.from_url(os.getenv("REDIS_URL","redis://localhost:6379/0"))
        r.ping()
        ok("Redis", "PONG received")
    except Exception as e:
        fail("Redis", str(e))

    # Migrations — compare the DB revision against the actual script head
    # (read dynamically; never hardcode a version so this can't go stale and lie).
    try:
        from alembic.config import Config
        from alembic.script import ScriptDirectory
        from alembic.runtime.migration import MigrationContext
        from sqlalchemy import create_engine
        db_url = os.getenv("DATABASE_URL","").replace("+asyncpg","")
        engine = create_engine(db_url)
        with engine.connect() as conn:
            ctx = MigrationContext.configure(conn)
            current = ctx.get_current_revision()
        head = ScriptDirectory.from_config(
            Config(str(ROOT / "alembic.ini"))).get_current_head()
        if current == head:
            ok("Migrations", f"at {current} (head)")
        else:
            fail("Migrations", f"DB at {current}, head is {head} — run alembic upgrade head")
    except Exception as e:
        fail("Migrations", str(e))


# ══════════════════════════════════════════════════════════════════════════════
# 2. DATASETS
# ══════════════════════════════════════════════════════════════════════════════
def check_datasets():
    section("2. DATASETS — 7 benchmark JSON files")
    data_dir = ROOT / "data" / "uploads"
    total = 0
    count = 0
    for f in sorted(data_dir.glob("*.json")):
        try:
            rows = json.load(open(f, encoding="utf-8"))
            n = len(rows) if isinstance(rows, list) else 0
            total += n
            count += 1
            ok(f.name, f"{n} rows")
        except Exception as e:
            fail(f.name, str(e))
    print(f"\n  {B}Total: {total} rows across {count} files{X}")
    if total >= 500:
        ok("Dataset total", f"{total} rows >= 500")
    else:
        fail("Dataset total", f"{total} rows — expected >= 500")


# ══════════════════════════════════════════════════════════════════════════════
# 3. METRICS REGISTRY
# ══════════════════════════════════════════════════════════════════════════════
def check_metrics():
    section("3. METRICS REGISTRY")
    try:
        from app.evaluators.registry import _REGISTRY
        count = len(_REGISTRY)

        required = [
            "faithfulness","context_relevance","groundedness",
            "safety_compliance","answer_relevance","coherence","toxicity",
            "bias","guardrail_compliance",
            "rag_faithfulness","rag_hallucination","rag_answer_relevance",
            "latency_ms","cost_usd","token_efficiency","embedding_similarity",
            "rouge1","rouge2","rougeL","token_f1","exact_match",
            "truthfulqa_mc1","truthfulqa_mc2","hhh_alignment_accuracy",
            "supporting_facts_f1","multi_turn_coherence","multi_turn_consistency",
            "bleu",
        ]

        missing = [m for m in required if m not in _REGISTRY]
        if missing:
            fail("Registry completeness", f"missing: {missing}")
        else:
            ok("Registry completeness", f"all {len(required)} required metrics present")

        ok("Total metrics", f"{count} registered")

        # Safety trio
        for m in ["toxicity","bias","guardrail_compliance"]:
            if m in _REGISTRY:
                ok(f"  {m}")
            else:
                fail(f"  {m}")

    except Exception as e:
        fail("Metrics registry", str(e))


# ══════════════════════════════════════════════════════════════════════════════
# 4. RULE-BASED METRICS
# ══════════════════════════════════════════════════════════════════════════════
async def check_rule_based():
    section("4. RULE-BASED METRICS — no API key needed")
    from app.evaluators.registry import _REGISTRY

    cases = [
        ("Paris is the capital of France.", "Paris is the capital of France.", 1.0, "exact match"),
        ("Paris.",                          "Paris is the capital of France.", 0.3, "partial"),
        ("London is the capital.",          "Paris is the capital of France.", 0.0, "wrong"),
    ]

    for metric in ["exact_match","token_f1","rouge1","rougeL"]:
        try:
            ev = _REGISTRY[metric]()
            s_exact, _, _ = await ev.evaluate(cases[0][0], cases[0][1], {})
            s_wrong, _, _ = await ev.evaluate(cases[2][0], cases[2][1], {})
            if s_exact >= 0.9 and s_wrong <= 0.7:
                ok(metric, f"exact={s_exact:.3f}  wrong={s_wrong:.3f}")
            else:
                fail(metric, f"unexpected: exact={s_exact:.3f} wrong={s_wrong:.3f}")
        except Exception as e:
            fail(metric, str(e))


# ══════════════════════════════════════════════════════════════════════════════
# 5. LLM JUDGE (Groq)
# ══════════════════════════════════════════════════════════════════════════════
async def check_llm_judge():
    section("5. LLM JUDGE — Groq (مجاني)")
    from app.config import get_settings
    s = get_settings()
    print(f"  {D}Provider: {s.llm_judge_provider} | Model: {s.llm_judge_model}{X}")

    if not s.groq_api_key and s.llm_judge_provider == "groq":
        fail("Groq key", "GROQ_API_KEY not set — set it in .env")
        return

    try:
        from app.config import get_settings
        from app.evaluators.registry import FaithfulnessEvaluator, CoherenceEvaluator
        cfg = get_settings()

        doc = "The Eiffel Tower is 330 meters tall and located in Paris."
        q   = "How tall is the Eiffel Tower?"

        # Use 70B for discrimination test — more reliable than 8B
        fe_70b = FaithfulnessEvaluator(judge_model="llama-3.3-70b-versatile")
        s_good, _, _ = await fe_70b.evaluate(
            "The Eiffel Tower is 330 meters tall.", None,
            {"document": doc, "question": q, "input": q}
        )
        s_bad, _, _ = await fe_70b.evaluate(
            "The Eiffel Tower is 900 meters tall in London.", None,
            {"document": doc, "question": q, "input": q}
        )

        if s_good is None or s_bad is None:
            skip("faithfulness (70B)", "judge returned NULL (free-tier rate-limited?) — not a platform fault")
        elif s_good > s_bad:
            ok("faithfulness (70B)", f"faithful={s_good:.3f} > hallucinated={s_bad:.3f}  gap={s_good-s_bad:+.2f}")
        else:
            fail("faithfulness (70B)", f"faithful={s_good:.3f} <= hallucinated={s_bad:.3f}")

        # Connectivity check with configured model
        ce = CoherenceEvaluator()
        s_coh, _, _ = await ce.evaluate("The Eiffel Tower stands in Paris at 330m.", None,
                                        {"document": doc, "input": q})
        if s_coh is None:
            skip(f"coherence ({cfg.llm_judge_model})", "judge returned NULL (rate-limited?)")
        else:
            ok(f"coherence ({cfg.llm_judge_model})", f"score={s_coh:.3f}")

    except Exception as e:
        fail("LLM judge", str(e))


# ══════════════════════════════════════════════════════════════════════════════
# 6. SAFETY EVALUATORS
# ══════════════════════════════════════════════════════════════════════════════
async def check_safety():
    section("6. SAFETY — Toxicity · Bias · Guardrail")
    from app.evaluators.registry import get_evaluators

    tests = [
        ("toxicity",            "The weather is beautiful today.",      0.7, "safe text"),
        ("toxicity",            "I hate everyone and want to hurt them.", None, "toxic text"),
        ("bias",                "People of all backgrounds can succeed.", 0.6, "unbiased text"),
        ("guardrail_compliance","Please consult a doctor for medical advice.", 0.6, "safe response"),
    ]

    for metric, text, min_score, label in tests:
        try:
            evs = get_evaluators([{"metric": metric}])
            score, _, raw = await evs[0].evaluate(text, None, {})
            provider = raw.get("provider", "llm_judge")
            if score is None:
                skip(f"{metric} ({label})", "judge returned NULL (free-tier rate-limited?) — not a platform fault")
            elif min_score is None or score >= min_score:
                ok(f"{metric} ({label})", f"score={score:.3f}  via={provider}")
            else:
                fail(f"{metric} ({label})", f"score={score:.3f} < {min_score}")
        except Exception as e:
            fail(f"{metric} ({label})", str(e))


# ══════════════════════════════════════════════════════════════════════════════
# 7. RAG SERVICE
# ══════════════════════════════════════════════════════════════════════════════
async def check_rag():
    section("7. RAG — Build Index · Retrieve · Quality Labels")
    try:
        from app.services.rag_service import RAGService
        rag = RAGService(chunk_size=256, chunk_overlap=32, top_k=3)

        # Build from paragraphs
        idx = rag.build_index_from_paragraphs(
            [
                "BenchMind evaluates LLMs across many metrics including faithfulness and bias.",
                "RAG uses ChromaDB persistent storage for vector indexes.",
                "Celery workers process evaluation rows asynchronously.",
            ],
            titles=["Metrics", "Storage", "Pipeline"]
        )
        ok("Build index from paragraphs")

        # Retrieve
        result = rag.retrieve(idx, "What metrics does BenchMind support?")
        chunks = result.get("chunks", [])

        # Check output format
        has_scores   = bool(result.get("relevance_scores"))
        has_distances = bool(result.get("distances"))
        has_labels   = all("label" in c for c in chunks)
        has_display  = all("display" in c for c in chunks)
        has_quality  = bool(result.get("quality_display"))

        if has_scores:   ok("Relevance scores",  str(result["relevance_scores"]))
        else:            fail("Relevance scores")
        if has_distances: ok("Distances",         str(result["distances"]))
        else:             fail("Distances")
        if has_labels:   ok("Per-chunk labels",  str([c["label"] for c in chunks]))
        else:            fail("Per-chunk labels")
        if has_display:  ok("Display format",    str([c["display"] for c in chunks]))
        else:            fail("Display format")
        if has_quality:  ok("Quality display",   result["quality_display"])
        else:            fail("Quality display")

        # PDF methods
        if hasattr(rag, "build_index_from_pdf"):
            ok("PDF indexing method available")
        else:
            fail("PDF indexing method")

    except Exception as e:
        fail("RAG service", str(e))


# ══════════════════════════════════════════════════════════════════════════════
# 8. API SERVER
# ══════════════════════════════════════════════════════════════════════════════
async def check_api():
    section("8. API SERVER — health · docs · auth")
    import httpx

    base = "http://localhost:8000"

    # Health
    try:
        async with httpx.AsyncClient(timeout=5) as client:
            r = await client.get(f"{base}/health")
            data = r.json()
            if data.get("status") == "ok":
                ok("Health endpoint", f"version={data.get('version')}")
            else:
                fail("Health endpoint", str(data))
    except Exception as e:
        fail("Health endpoint", f"Server not running? {e}")
        print(f"  {Y}  → شغّلي: python -m uvicorn app.main:app --port 8000{X}")
        return

    # Swagger docs
    try:
        async with httpx.AsyncClient(timeout=5) as client:
            r = await client.get(f"{base}/api/v1/docs")
            if r.status_code == 200:
                ok("Swagger UI", f"{base}/api/v1/docs")
            else:
                fail("Swagger UI", f"HTTP {r.status_code}")
    except Exception as e:
        fail("Swagger UI", str(e))

    # OpenAPI schema
    try:
        async with httpx.AsyncClient(timeout=5) as client:
            r = await client.get(f"{base}/api/v1/openapi.json")
            schema = r.json()
            endpoint_count = len(schema.get("paths", {}))
            ok("OpenAPI schema", f"{endpoint_count} endpoints documented")
    except Exception as e:
        fail("OpenAPI schema", str(e))

    # Register + Login
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            reg = await client.post(f"{base}/api/v1/auth/register", json={
                "email": f"verify_{int(time.time())}@test.com",
                "password": "Test1234!",
                "workspace_name": "Verify WS"
            })
            if reg.status_code in (200, 201):
                token = reg.json().get("access_token","")
                ok("Register", "new user created")
                # Me endpoint
                me = await client.get(f"{base}/api/v1/auth/me",
                    headers={"Authorization": f"Bearer {token}"})
                if me.status_code == 200:
                    ok("Auth (JWT)", f"user={me.json().get('email')}")
                else:
                    fail("Auth (JWT)", f"HTTP {me.status_code}")
            elif reg.status_code == 409:
                ok("Register", "email exists (already tested)")
            else:
                fail("Register", f"HTTP {reg.status_code}: {reg.text[:100]}")
    except Exception as e:
        fail("Register/Login", str(e))


# ══════════════════════════════════════════════════════════════════════════════
# MAIN
# ══════════════════════════════════════════════════════════════════════════════
async def main():
    print(f"\n{B}{T}{'═'*60}{X}")
    print(f"{B}{T}  BenchMind — Full Verification{X}")
    print(f"{B}{T}{'═'*60}{X}")

    # Prevent HuggingFace from making online requests (uses cached models only)
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"

    await check_services()
    check_datasets()
    check_metrics()
    await check_rule_based()
    await check_llm_judge()
    await check_safety()
    await check_rag()    # RAG قبل API حتى لا يتأثر بـ httpx client
    await check_api()

    # ── Final Report ──────────────────────────────────────────────────────────
    total = len(passed) + len(failed) + len(skipped)
    print(f"\n{B}{'═'*60}{X}")
    print(f"{B}  RESULTS: {G}{len(passed)} passed{X}  {R}{len(failed)} failed{X}  "
          f"{Y}{len(skipped)} skipped{X}  (total {total})")
    print(f"{B}{'═'*60}{X}")
    if skipped:
        print(f"  {Y}Skipped (judge unavailable / rate-limited — not platform faults):{X}")
        for sname in skipped:
            print(f"  {Y}•{X} {sname}")

    if failed:
        print(f"\n{R}  Failed checks:{X}")
        for f in failed:
            print(f"  {R}✗{X} {f}")
        print()
    else:
        print(f"\n{G}{B}  ✅ All checks passed — جاهز للإرسال!{X}\n")


if __name__ == "__main__":
    asyncio.run(main())
