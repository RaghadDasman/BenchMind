"""Regenerate report.xlsx + report.pdf from a REAL Groq run (overwrites the
root-level deliverables with current, computed numbers). Needs API + worker up."""
import io, json, time, sys
from pathlib import Path
import httpx

ROOT = Path(__file__).resolve().parent.parent
BASE = "http://127.0.0.1:8000/api/v1"
ts = int(time.time())

a = httpx.Client(base_url=BASE, timeout=120)
tok = a.post("/auth/register", json={"email": f"report_{ts}@b.io",
             "password": "Test1234!", "workspace_name": "Report"}).json()["access_token"]
c = httpx.Client(base_url=BASE, timeout=180, headers={"Authorization": f"Bearer {tok}"})

pid = c.post("/projects/", json={"name": "Report Run", "description": "real artifact"}).json()["id"]
did = c.post(f"/projects/{pid}/datasets/", json={"name": "xsum", "task_type": "SUMMARIZATION"}).json()["id"]

# real XSum rows — n=8 keeps the burst within Groq free-tier rate limits (0% errors)
rows = json.loads((ROOT / "data" / "uploads" / "xsum_summarization_100.json").read_text(encoding="utf-8"))[:8]
buf = io.BytesIO(json.dumps(rows).encode())
c.post(f"/projects/{pid}/datasets/{did}/import/json",
       files={"file": ("xsum.json", buf, "application/json")})

mid = c.post("/model-configs/", json={"name": "groq-8b", "provider": "groq",
             "model_name": "llama-3.1-8b-instant", "seed": 42}).json()["id"]
prid = c.post(f"/projects/{pid}/prompts/", json={"name": "sum-optimized",
              "content": ("Write a single one-sentence summary of the news article below. "
                          "Output ONLY the summary sentence — no preamble, no labels, no quotes, "
                          "max ~25 words.\n\nArticle:\n{{input}}\n\nSummary:")}).json()["id"]
etid = c.post("/eval-templates/", json={"name": "sum-metrics", "metric_configs": [
              {"metric": "rouge1"}, {"metric": "rougeL"}, {"metric": "token_f1"},
              {"metric": "latency_ms"}]}).json()["id"]

rid = c.post(f"/projects/{pid}/runs/", json={"dataset_id": did, "model_config_id": mid,
             "prompt_template_id": prid, "eval_template_id": etid,
             "experiment_name": "report"}).json().get("id")
print(f"run {rid} launched; polling...")
status = "pending"
for _ in range(60):
    time.sleep(3)
    status = c.get(f"/projects/{pid}/runs/{rid}").json().get("status")
    if status in ("completed", "failed"):
        break
print(f"run status: {status}")

an = c.get(f"/projects/{pid}/runs/{rid}/analytics").json()
print("\n=== REAL ANALYTICS ===")
for m in an.get("metric_summaries", []):
    print(f"  {m['metric_name']:14} mean={m['mean']:.4f}  median={m['median']:.4f}  "
          f"p95={m['p95']:.4f}  n={m['count']}")
print(f"  cost=${an.get('total_cost_usd',0):.6f}  mean_latency={an.get('mean_latency_ms',0):.0f}ms  "
      f"error_rate={an.get('error_rate',0)*100:.1f}%")

# download the two report deliverables
xlsx = c.get(f"/projects/{pid}/runs/{rid}/export/xlsx")
(ROOT / "report.xlsx").write_bytes(xlsx.content)
pdf = c.get(f"/projects/{pid}/runs/{rid}/export/pdf")
(ROOT / "report.pdf").write_bytes(pdf.content)
print(f"\n  wrote report.xlsx ({len(xlsx.content):,} bytes)  +  report.pdf ({len(pdf.content):,} bytes)")
print(f"  run_id={rid}")
