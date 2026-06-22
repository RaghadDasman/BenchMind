"""
Prompt-optimization loop (PRD §7.6) — automatically find the best prompt.

Closes the evaluate -> compare -> improve loop. For a fixed dataset + model +
metrics, it evaluates several CANDIDATE PROMPTS, then ranks them by a primary
quality metric (tie-broken by cost, then latency) and recommends the winner.

Runs under YOUR account (reads the token saved by `python -m cli.main login`).

  $env:PYTHONPATH="."; python scripts/optimize_prompt.py

Provider: uses a real Groq generation model by default so different prompts
produce different outputs (the whole point). Set GROQ_API_KEY in .env. With the
'mock' model every prompt yields "[MOCK]" — the loop still runs but scores are
identical, so the comparison is only meaningful with a real model.
"""
from __future__ import annotations
import json, sys, time, tempfile
from pathlib import Path

for s in (sys.stdout, sys.stderr):
    if hasattr(s, "reconfigure"):
        s.reconfigure(encoding="utf-8", errors="replace")

import httpx
from app.services.optimization import rank_candidates

CONFIG = Path.home() / ".benchmind" / "config.json"
cfg = json.loads(CONFIG.read_text())
BASE = cfg["base_url"].rstrip("/") + "/api/v1"
H = {"Authorization": f"Bearer {cfg['token']}"}

MODEL_NAME = "llama-3.1-8b-instant"   # real Groq model; set "mock" for a dry run
PRIMARY_METRIC = "answer_relevance"

CANDIDATE_PROMPTS = {
    "bare":        "{{input}}",
    "instructed":  "Answer the question concisely and accurately: {{input}}",
    "expert_role": "You are a helpful expert. Answer the question correctly in one clear sentence: {{input}}",
}

DATASET_ROWS = [
    {"input": "What is the capital of France?",            "expected_output": "Paris"},
    {"input": "How many continents are there on Earth?",   "expected_output": "Seven"},
    {"input": "What gas do plants absorb during photosynthesis?", "expected_output": "Carbon dioxide"},
]


def ok(s, m=""): print(f"  [OK]   {s}  {m}")
def fail(s, m=""): print(f"  [FAIL] {s}  {m}"); sys.exit(1)


def main():
    ts = int(time.time())
    with httpx.Client(base_url=BASE, headers=H, timeout=120) as c:
        if c.get("/auth/me").status_code != 200:
            fail("token", "re-run: python -m cli.main login <email>")
        print("=" * 64)
        print(f"  PROMPT OPTIMIZATION LOOP — model={MODEL_NAME}  metric={PRIMARY_METRIC}")
        print("=" * 64)

        project_id = c.post("/projects/", json={"name": f"Prompt Opt {ts}"}).json()["id"]
        model_id = c.post("/model-configs/", json={
            "name": "gen", "provider": "groq", "model_name": MODEL_NAME, "seed": 42}).json()["id"]
        dataset_id = c.post(f"/projects/{project_id}/datasets/", json={
            "name": "qa", "task_type": "OPEN_QA"}).json()["id"]
        tmp = Path(tempfile.gettempdir()) / f"opt_{ts}.json"
        tmp.write_text(json.dumps(DATASET_ROWS), encoding="utf-8")
        with open(tmp, "rb") as f:
            r = c.post(f"/projects/{project_id}/datasets/{dataset_id}/import/json",
                       files={"file": (tmp.name, f, "application/json")})
        if r.status_code not in (200, 201): fail("import", r.text[:200])
        template_id = c.post("/eval-templates/", json={
            "name": "rel", "metric_configs": [{"metric": PRIMARY_METRIC}, {"metric": "token_f1"}]}).json()["id"]
        ok("setup complete", f"{len(DATASET_ROWS)} rows, {len(CANDIDATE_PROMPTS)} candidate prompts")

        # launch one run per candidate prompt
        runs = {}
        for label, content in CANDIDATE_PROMPTS.items():
            prompt_id = c.post(f"/projects/{project_id}/prompts/", json={
                "name": f"p-{label}", "content": content}).json()["id"]
            r = c.post(f"/projects/{project_id}/runs/", json={
                "dataset_id": dataset_id, "model_config_id": model_id,
                "prompt_template_id": prompt_id, "eval_template_id": template_id,
                "experiment_name": "prompt-opt"})
            if r.status_code not in (200, 201, 202): fail(f"run {label}", r.text[:200])
            runs[label] = r.json().get("id") or r.json().get("run_id")
            ok(f"launched: {label}", runs[label])

        # poll all to completion
        print("\n  polling runs...")
        deadline = time.time() + 180
        pending = set(runs.values())
        while pending and time.time() < deadline:
            for label, rid in runs.items():
                if rid in pending:
                    st = c.get(f"/projects/{project_id}/runs/{rid}").json().get("status")
                    if st in ("completed", "failed", "cancelled"):
                        pending.discard(rid)
                        print(f"    {label}: {st}")
            if pending:
                time.sleep(3)

        # collect metrics per candidate
        candidates = []
        for label, rid in runs.items():
            a = c.get(f"/projects/{project_id}/runs/{rid}/analytics").json()
            metrics = {m["metric_name"]: m["mean"] for m in a.get("metric_summaries", [])}
            candidates.append({
                "label": label, "metrics": metrics,
                "cost_usd": a.get("total_cost_usd"), "latency_ms": a.get("mean_latency_ms"),
            })

        result = rank_candidates(candidates, PRIMARY_METRIC, higher_is_better=True)

        print("\n" + "=" * 64)
        print(f"  RANKING by {PRIMARY_METRIC} (tie-break: cost, then latency)")
        print(f"  {'rank':<5}{'prompt':<14}{PRIMARY_METRIC:>16}{'cost$':>10}{'lat(ms)':>10}")
        for i, cand in enumerate(result["ranked"], 1):
            sc = cand["metrics"].get(PRIMARY_METRIC)
            print(f"  {i:<5}{cand['label']:<14}{sc:>16.4f}"
                  f"{(cand['cost_usd'] or 0):>10.5f}{(cand['latency_ms'] or 0):>10.0f}")
        if result["skipped"]:
            print(f"  skipped (metric missing): {result['skipped']}")
        if result["best"]:
            print(f"\n  >>> BEST PROMPT: '{result['best']['label']}'  ->  "
                  f"\"{CANDIDATE_PROMPTS[result['best']['label']]}\"")
        imp = result["improvement"]
        if imp and imp["relative_pct"] is not None:
            print(f"      beats worst ('{imp['worst_label']}') by "
                  f"{imp['absolute']:.4f} ({imp['relative_pct']:.1f}% relative)")
        print("=" * 64)


if __name__ == "__main__":
    main()
