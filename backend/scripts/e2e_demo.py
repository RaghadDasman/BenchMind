"""
BenchMind — End-to-End Demo
============================
يطبّق كل خطوات Swagger UI تلقائياً:
  1. Register + Login
  2. Create Project
  3. Create Dataset + Import JSON
  4. Create Model Config (Groq)
  5. Create Eval Template
  6. Create Prompt
  7. Launch Evaluation Run
  8. Poll until complete
  9. Show Analytics

التشغيل (API server يجب يكون شغّالاً):
    python scripts/e2e_demo.py
"""

from __future__ import annotations
import asyncio, json, sys, time, os
from pathlib import Path

for s in (sys.stdout, sys.stderr):
    if hasattr(s, "reconfigure"):
        s.reconfigure(encoding="utf-8", errors="replace")

try:
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).parent.parent / ".env")
except ImportError:
    pass

ROOT    = Path(__file__).parent.parent
BASE    = "http://localhost:8000/api/v1"
UPLOADS = ROOT / "data" / "uploads"

# Colors
G = "\033[92m"; R = "\033[91m"; Y = "\033[93m"
T = "\033[96m"; B = "\033[1m";  D = "\033[90m"; X = "\033[0m"

def ok(step, msg=""):   print(f"  {G}✓{X} {B}{step}{X}  {D}{msg}{X}")
def fail(step, msg=""):
    print(f"  {R}✗{X} {B}{step}{X}  {R}{msg}{X}")
    sys.exit(1)
def info(msg):          print(f"  {D}{msg}{X}")
def section(title):
    print(f"\n{B}{T}{'─'*55}{X}")
    print(f"{B}{T}  {title}{X}")
    print(f"{B}{T}{'─'*55}{X}")


async def main():
    import httpx

    print(f"\n{B}{T}{'═'*55}{X}")
    print(f"{B}{T}  BenchMind — End-to-End Demo{X}")
    print(f"{B}{T}{'═'*55}{X}")

    ts = int(time.time())
    email = f"demo_{ts}@benchmind.io"

    async with httpx.AsyncClient(base_url=BASE, timeout=60) as c:

        # ── 1. Register ────────────────────────────────────────────────
        section("1️⃣  Register + Login")
        r = await c.post("/auth/register", json={
            "email": email,
            "password": "Demo1234!",
            "workspace_name": "BenchMind Demo"
        })
        if r.status_code not in (200, 201):
            fail("Register", f"HTTP {r.status_code}: {r.text[:200]}")
        token = r.json().get("access_token", "")
        ok("Register", f"user={email}")
        ok("Token", token[:30] + "...")

        headers = {"Authorization": f"Bearer {token}"}

        # ── 2. Create Project ──────────────────────────────────────────
        section("2️⃣  Create Project")
        r = await c.post("/projects/", json={"name": "BenchMind Demo Project",
                         "description": "E2E test"}, headers=headers)
        if r.status_code not in (200, 201): fail("Create Project", r.text[:200])
        project_id = r.json()["id"]
        ok("Project created", f"id={project_id}")

        # ── 3. Create Dataset ──────────────────────────────────────────
        section("3️⃣  Create Dataset")
        r = await c.post(f"/projects/{project_id}/datasets/",
                         json={"name": "XSum Summarization", "task_type": "SUMMARIZATION"},
                         headers=headers)
        if r.status_code not in (200, 201): fail("Create Dataset", r.text[:200])
        dataset_id = r.json()["id"]
        ok("Dataset created", f"id={dataset_id}")

        # ── 4. Import JSON ─────────────────────────────────────────────
        section("4️⃣  Import JSON (xsum_summarization_100.json)")
        json_file = UPLOADS / "xsum_summarization_100.json"
        if not json_file.exists():
            fail("Import JSON", f"File not found: {json_file}")

        with open(json_file, "rb") as f:
            r = await c.post(
                f"/projects/{project_id}/datasets/{dataset_id}/import/json",
                files={"file": ("xsum_summarization_100.json", f, "application/json")},
                headers=headers,
            )
        if r.status_code not in (200, 201): fail("Import JSON", r.text[:200])
        result = r.json()
        ok("JSON imported", f"rows={result.get('rows_imported')}  status={result.get('status')}")

        # ── 5. Preview rows ────────────────────────────────────────────
        section("5️⃣  Preview Rows")
        r = await c.get(f"/projects/{project_id}/datasets/{dataset_id}/rows",
                        params={"page": 1, "page_size": 3}, headers=headers)
        if r.status_code != 200: fail("Get Rows", r.text[:200])
        data = r.json()
        ok("Rows fetched", f"total={data.get('total')}  showing first 3:")
        for row in data.get("items", []):
            inp = (row.get("input") or "")[:70].replace("\n", " ")
            info(f"  row[{row.get('row_index')}]: {inp}...")

        # ── 6. Model Config ────────────────────────────────────────────
        section("6️⃣  Create Model Config (Groq — مجاني)")
        r = await c.post("/model-configs/", json={
            "name":        "Groq LLaMA 3.1 8B",
            "provider":    "groq",
            "model_name":  "llama-3.1-8b-instant",
            "api_key_ref": "GROQ_API_KEY",
        }, headers=headers)
        if r.status_code not in (200, 201): fail("Model Config", r.text[:200])
        model_id = r.json()["id"]
        ok("Model config created", f"provider=groq  model=llama-3.1-8b-instant  id={model_id}")

        # ── 7. Eval Template ───────────────────────────────────────────
        section("7️⃣  Create Eval Template (3 metrics)")
        r = await c.post("/eval-templates/", json={
            "name": "quick-rouge",
            "metric_configs": [
                {"metric": "rouge1"},
                {"metric": "rougeL"},
                {"metric": "latency_ms"},
            ]
        }, headers=headers)
        if r.status_code not in (200, 201): fail("Eval Template", r.text[:200])
        template_id = r.json()["id"]
        ok("Eval template created", f"metrics=[rouge1, rougeL, latency_ms]  id={template_id}")

        # ── 8. Prompt Template ─────────────────────────────────────────
        section("8️⃣  Create Prompt Template")
        r = await c.post(f"/projects/{project_id}/prompts/", json={
            "name":    "summarize-v1",
            "content": "Summarize the following text in one sentence:\n\n{{input}}\n\nSummary:",
        }, headers=headers)
        if r.status_code not in (200, 201): fail("Prompt", r.text[:200])
        prompt_id = r.json()["id"]
        ok("Prompt created", f"id={prompt_id}")

        # ── 9. Launch Run ──────────────────────────────────────────────
        section("9️⃣  Launch Evaluation Run 🚀")
        info("تشغيل التقييم على أول 5 rows فقط (للسرعة)...")
        r = await c.post(f"/projects/{project_id}/runs/", json={
            "dataset_id":       dataset_id,
            "model_config_id":  model_id,
            "prompt_template_id": prompt_id,
            "eval_template_id": template_id,
            "experiment_name":  "e2e-demo",
            "max_rows":         5,
        }, headers=headers)
        if r.status_code not in (200, 201, 202): fail("Launch Run", r.text[:300])
        run_data = r.json()
        run_id   = run_data.get("id") or run_data.get("run_id")
        ok("Run launched", f"id={run_id}  status={run_data.get('status','pending')}")

        # ── 10. Poll until complete ────────────────────────────────────
        section("🔄  Polling — انتظار اكتمال التقييم")
        max_wait = 120
        start    = time.time()
        status   = "pending"

        while time.time() - start < max_wait:
            r = await c.get(f"/projects/{project_id}/runs/{run_id}", headers=headers)
            if r.status_code == 200:
                status = r.json().get("status", "unknown")
                elapsed = int(time.time() - start)
                print(f"  {D}[{elapsed:>3}s]{X}  status = {Y}{status}{X}", end="\r")
                if status in ("completed", "failed", "cancelled"):
                    print()
                    break
            await asyncio.sleep(3)

        if status == "completed":
            ok("Run completed!", f"took {int(time.time()-start)}s")
        elif status == "failed":
            fail("Run failed", "تحققي من Celery worker")
        else:
            print(f"\n  {Y}⚠{X}  Status = {status} after {int(time.time()-start)}s")
            info("ربما Celery worker مو شغّال — شغّليه ثم أعيدي")

        # ── 11. Analytics ──────────────────────────────────────────────
        section("📊  Analytics — النتائج")
        r = await c.get(f"/projects/{project_id}/runs/{run_id}/analytics", headers=headers)
        if r.status_code != 200:
            info(f"Analytics HTTP {r.status_code} — قد يحتاج Run يكتمل أولاً")
        else:
            data = r.json()
            metrics = data.get("metric_summaries", [])
            if metrics:
                print(f"\n  {B}{'Metric':<25} {'Mean':>7}  {'Median':>8}  {'P95':>7}{X}")
                print(f"  {'─'*52}")
                for vals in metrics:
                    name   = vals.get("metric_name", "?")
                    mean   = vals.get("mean",   0)
                    median = vals.get("median", 0)
                    p95    = vals.get("p95",    0)
                    bar    = G if mean >= 0.6 else Y if mean >= 0.3 else R
                    print(f"  {name:<25} {bar}{mean:>7.3f}{X}  {median:>8.3f}  {p95:>7.3f}")
                print(f"\n  {D}cost=${data.get('total_cost_usd',0):.4f}  "
                      f"mean_latency={data.get('mean_latency_ms',0):.0f}ms  "
                      f"p95_latency={data.get('p95_latency_ms',0):.0f}ms  "
                      f"error_rate={data.get('error_rate',0):.1%}{X}")
                ok("\nAnalytics fetched", f"{len(metrics)} metrics")
            else:
                info("لا توجد نتائج بعد — قد يكون الـ run لم يكتمل")

        # ── Summary ────────────────────────────────────────────────────
        print(f"\n{B}{G}{'═'*55}{X}")
        print(f"{B}{G}  ✅ Demo Complete!{X}")
        print(f"{B}{G}{'═'*55}{X}")
        print(f"\n  {D}Project ID:  {project_id}")
        print(f"  Dataset ID:  {dataset_id}")
        print(f"  Run ID:      {run_id}")
        print(f"  Status:      {status}{X}\n")


if __name__ == "__main__":
    asyncio.run(main())
