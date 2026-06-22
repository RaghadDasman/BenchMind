"""
Phase 7 helper — create a completed evaluation run UNDER YOUR OWN account
(reads the token saved by `python -m cli.main login`) so the CLI `gate`
command can access it. Uses the mock provider → free, no API key, deterministic.

Run:
  python scripts/setup_gate_run.py

Prints PROJECT_ID and RUN_ID to paste into:
  python -m cli.main gate <PROJECT_ID> <RUN_ID> --thresholds gate_thresholds_mock.json
"""
from __future__ import annotations
import json, sys, time, tempfile
from pathlib import Path

for s in (sys.stdout, sys.stderr):
    if hasattr(s, "reconfigure"):
        s.reconfigure(encoding="utf-8", errors="replace")

import httpx

CONFIG = Path.home() / ".benchmind" / "config.json"
cfg = json.loads(CONFIG.read_text())
BASE = cfg["base_url"].rstrip("/") + "/api/v1"
H = {"Authorization": f"Bearer {cfg['token']}"}


def ok(s, m=""): print(f"  [OK]   {s}  {m}")
def fail(s, m=""): print(f"  [FAIL] {s}  {m}"); sys.exit(1)


def main():
    ts = int(time.time())
    with httpx.Client(base_url=BASE, headers=H, timeout=90) as c:
        # sanity: token still valid?
        r = c.get("/auth/me")
        if r.status_code != 200:
            fail("token", f"{r.status_code} — re-run: python -m cli.main login <email>")
        ok("authenticated as", r.json()["email"])

        r = c.post("/projects/", json={"name": f"Gate Demo {ts}"})
        project_id = r.json()["id"]; ok("project", project_id)

        r = c.post("/model-configs/", json={
            "name": "mock", "provider": "groq", "model_name": "mock", "seed": 42})
        if r.status_code not in (200, 201): fail("model-config", r.text[:200])
        model_id = r.json()["id"]; ok("model config", "mock")

        r = c.post(f"/projects/{project_id}/datasets/", json={
            "name": "sentiment-clf", "task_type": "CLASSIFICATION"})
        dataset_id = r.json()["id"]; ok("dataset", dataset_id)

        rows = [
            {"input": "Great product, loved it!",  "expected_output": "[MOCK]"},
            {"input": "Best purchase this year.",   "expected_output": "[MOCK]"},
            {"input": "Terrible, broke instantly.", "expected_output": "positive"},
            {"input": "Waste of money.",            "expected_output": "negative"},
        ]
        tmp = Path(tempfile.gettempdir()) / f"gate_{ts}.json"
        tmp.write_text(json.dumps(rows), encoding="utf-8")
        with open(tmp, "rb") as f:
            r = c.post(f"/projects/{project_id}/datasets/{dataset_id}/import/json",
                       files={"file": (tmp.name, f, "application/json")})
        if r.status_code not in (200, 201): fail("import", r.text[:200])
        ok("rows imported", f"{r.json().get('rows_imported')} rows")

        r = c.post("/eval-templates/", json={
            "name": "clf-metrics",
            "metric_configs": [{"metric": "classification_accuracy"}, {"metric": "exact_match"}]})
        template_id = r.json()["id"]; ok("eval template", "classification_accuracy + exact_match")

        r = c.post(f"/projects/{project_id}/prompts/", json={
            "name": "clf-prompt", "content": "Classify sentiment: {{input}}"})
        prompt_id = r.json()["id"]; ok("prompt", "created")

        r = c.post(f"/projects/{project_id}/runs/", json={
            "dataset_id": dataset_id, "model_config_id": model_id,
            "prompt_template_id": prompt_id, "eval_template_id": template_id,
            "experiment_name": "gate-demo"})
        if r.status_code not in (200, 201, 202): fail("run", r.text[:300])
        run_id = r.json().get("id") or r.json().get("run_id")
        ok("run launched", run_id)

        status = "pending"; start = time.time()
        while time.time() - start < 90:
            status = c.get(f"/projects/{project_id}/runs/{run_id}").json().get("status", "?")
            print(f"  [{int(time.time()-start):>3}s] status={status}", end="\r")
            if status in ("completed", "failed", "cancelled"): print(); break
            time.sleep(2)
        if status != "completed": fail("run", f"status={status}")
        ok("run completed", f"{int(time.time()-start)}s")

        print("\n" + "=" * 60)
        print(f"  PROJECT_ID = {project_id}")
        print(f"  RUN_ID     = {run_id}")
        print("=" * 60)
        print("\n  Next:")
        print(f"  python -m cli.main gate {project_id} {run_id} --thresholds gate_thresholds_mock.json\n")


if __name__ == "__main__":
    main()
