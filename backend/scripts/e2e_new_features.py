"""
End-to-end verification of the features added to close PRD §8 / §9 gaps.

Runs against a LIVE API (http://localhost:8000) + Celery worker, exercising:
  * Reproducibility seed         — model config persists `seed`
  * Model-config versioning      — POST /model-configs/{id}/versions
  * Dataset versioning           — POST /datasets/{id}/versions
  * Classification metric        — classification_accuracy
  * Classification macro-F1      — appears in /analytics report

Uses the mock provider (model_name="mock") so it is deterministic and $0 —
predictions are always "[MOCK]". The dataset deliberately uses "[MOCK]" as
the gold label for some rows so accuracy and macro-F1 are non-trivial:
    golds = ["[MOCK]", "[MOCK]", "positive", "negative"]  → acc=0.5, macroF1≈0.33
"""
from __future__ import annotations
import asyncio, json, sys, time, tempfile
from pathlib import Path

for s in (sys.stdout, sys.stderr):
    if hasattr(s, "reconfigure"):
        s.reconfigure(encoding="utf-8", errors="replace")

import os as _os
BASE = _os.getenv("E2E_BASE", "http://localhost:8000/api/v1")


def ok(s, m=""):   print(f"  [OK]   {s}  {m}")
def fail(s, m=""): print(f"  [FAIL] {s}  {m}"); sys.exit(1)
def info(m):       print(f"         {m}")
def section(t):    print(f"\n=== {t} ===")


async def main():
    import httpx
    ts = int(time.time())
    email = f"feat_{ts}@benchmind.io"

    async with httpx.AsyncClient(base_url=BASE, timeout=60) as c:
        section("1. Register + Login")
        r = await c.post("/auth/register", json={
            "email": email, "password": "Demo1234!", "workspace_name": "Feat Test"})
        if r.status_code not in (200, 201): fail("register", f"{r.status_code} {r.text[:200]}")
        token = r.json()["access_token"]
        H = {"Authorization": f"Bearer {token}"}
        ok("registered", email)

        r = await c.post("/projects/", json={"name": "Feat Project"}, headers=H)
        project_id = r.json()["id"]; ok("project", project_id)

        # ── Seed + model-config versioning ─────────────────────────────
        section("2. Model config WITH seed=42  (PRD §7.3)")
        r = await c.post("/model-configs/", json={
            "name": "mock-deterministic", "provider": "groq",
            "model_name": "mock", "seed": 42}, headers=H)
        if r.status_code not in (200, 201): fail("model-config", r.text[:200])
        mc = r.json(); model_id = mc["id"]
        if mc.get("seed") != 42: fail("seed persisted", f"got {mc.get('seed')}")
        ok("model config created", f"seed={mc['seed']}  version={mc['version']}")

        section("3. Model-config versioning  (PRD §9)")
        r = await c.post(f"/model-configs/{model_id}/versions", json={
            "name": "mock-deterministic", "provider": "groq",
            "model_name": "mock", "seed": 123}, headers=H)
        if r.status_code not in (200, 201): fail("model version", r.text[:200])
        v2 = r.json()
        if v2["version"] != 2 or v2["parent_id"] != model_id:
            fail("model version", f"version={v2['version']} parent={v2['parent_id']}")
        ok("model config v2", f"version={v2['version']}  parent_id={v2['parent_id'][:8]}  seed={v2['seed']}")

        # ── Classification dataset ─────────────────────────────────────
        section("4. Classification dataset + import")
        r = await c.post(f"/projects/{project_id}/datasets/", json={
            "name": "sentiment-clf", "task_type": "CLASSIFICATION"}, headers=H)
        dataset_id = r.json()["id"]; ok("dataset", dataset_id)

        rows = [
            {"input": "Great product, loved it!",  "expected_output": "[MOCK]"},
            {"input": "Best purchase this year.",   "expected_output": "[MOCK]"},
            {"input": "Terrible, broke instantly.", "expected_output": "positive"},
            {"input": "Waste of money.",            "expected_output": "negative"},
        ]
        tmp = Path(tempfile.gettempdir()) / f"clf_{ts}.json"
        tmp.write_text(json.dumps(rows), encoding="utf-8")
        with open(tmp, "rb") as f:
            r = await c.post(f"/projects/{project_id}/datasets/{dataset_id}/import/json",
                             files={"file": (tmp.name, f, "application/json")}, headers=H)
        if r.status_code not in (200, 201): fail("import", r.text[:200])
        ok("rows imported", f"{r.json().get('rows_imported')} rows")

        section("5. Dataset versioning  (PRD §9)")
        r = await c.post(f"/projects/{project_id}/datasets/{dataset_id}/versions", json={
            "name": "sentiment-clf", "task_type": "CLASSIFICATION"}, headers=H)
        if r.status_code not in (200, 201): fail("dataset version", r.text[:200])
        dv = r.json()
        if dv["version"] != 2 or dv["parent_id"] != dataset_id:
            fail("dataset version", f"version={dv['version']} parent={dv['parent_id']}")
        ok("dataset v2", f"version={dv['version']}  parent_id={dv['parent_id'][:8]}")

        # ── Eval template + prompt + run ───────────────────────────────
        section("6. Eval template (classification_accuracy + exact_match)")
        r = await c.post("/eval-templates/", json={
            "name": "clf-metrics",
            "metric_configs": [{"metric": "classification_accuracy"}, {"metric": "exact_match"}]},
            headers=H)
        template_id = r.json()["id"]; ok("eval template", template_id)

        r = await c.post(f"/projects/{project_id}/prompts/", json={
            "name": "clf-prompt", "content": "Classify sentiment: {{input}}"}, headers=H)
        prompt_id = r.json()["id"]; ok("prompt", prompt_id)

        section("7. Launch run (mock provider, 4 rows)")
        r = await c.post(f"/projects/{project_id}/runs/", json={
            "dataset_id": dataset_id, "model_config_id": model_id,
            "prompt_template_id": prompt_id, "eval_template_id": template_id,
            "experiment_name": "feat-test"}, headers=H)
        if r.status_code not in (200, 201, 202): fail("run", r.text[:300])
        run_id = r.json().get("id") or r.json().get("run_id")
        ok("run launched", run_id)

        section("8. Poll until complete")
        status = "pending"; start = time.time()
        while time.time() - start < 90:
            r = await c.get(f"/projects/{project_id}/runs/{run_id}", headers=H)
            status = r.json().get("status", "?")
            print(f"  [{int(time.time()-start):>3}s] status={status}", end="\r")
            if status in ("completed", "failed", "cancelled"): print(); break
            await asyncio.sleep(2)
        if status != "completed": fail("run", f"status={status}")
        ok("run completed", f"{int(time.time()-start)}s")

        section("9. Analytics — verify classification_accuracy + macro-F1")
        r = await c.get(f"/projects/{project_id}/runs/{run_id}/analytics", headers=H)
        if r.status_code != 200: fail("analytics", r.text[:200])
        summaries = {m["metric_name"]: m for m in r.json()["metric_summaries"]}
        info("metrics returned: " + ", ".join(summaries))
        if "classification_accuracy" not in summaries:
            fail("classification_accuracy", "missing from report")
        ok("classification_accuracy", f"mean={summaries['classification_accuracy']['mean']:.3f}")
        if "classification_macro_f1" not in summaries:
            fail("classification_macro_f1", "missing from report")
        ok("classification_macro_f1", f"value={summaries['classification_macro_f1']['mean']:.3f}")

        print("\n  *** ALL NEW FEATURES VERIFIED END-TO-END ***\n")


if __name__ == "__main__":
    asyncio.run(main())
