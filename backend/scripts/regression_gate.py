"""
Regression gate CLI (PRD §7.6 / §13) — the CI hook.

Compares a CANDIDATE run's aggregate metric vector to a BASELINE run and exits
NON-ZERO if any metric regressed beyond tolerance, so a CI pipeline fails the
build when a prompt / RAG-config change quietly degraded quality.

Runs under YOUR account (reads the token saved by `python -m cli.main login`).

  $env:PYTHONPATH="."
  python scripts/regression_gate.py --project <PID> --candidate <RUN_ID> [--baseline <RUN_ID>]
                                    [--epsilon 0.02] [--judge-epsilon 0.05]

If --baseline is omitted, the candidate run's stored baseline_run_id is used.
Exit codes:  0 = no regression (or no baseline set)   1 = regression   2 = error
"""
from __future__ import annotations
import argparse
import json
import sys
from pathlib import Path

for s in (sys.stdout, sys.stderr):
    if hasattr(s, "reconfigure"):
        s.reconfigure(encoding="utf-8", errors="replace")

import httpx

CONFIG = Path.home() / ".benchmind" / "config.json"


def main() -> int:
    ap = argparse.ArgumentParser(description="Fail CI when a run regresses vs its baseline.")
    ap.add_argument("--project", required=True)
    ap.add_argument("--candidate", required=True)
    ap.add_argument("--baseline", default=None)
    ap.add_argument("--epsilon", type=float, default=0.02)
    ap.add_argument("--judge-epsilon", type=float, default=0.05)
    args = ap.parse_args()

    try:
        cfg = json.loads(CONFIG.read_text())
    except Exception as e:
        print(f"ERROR: cannot read {CONFIG} — run `python -m cli.main login` first ({e})")
        return 2

    base = cfg["base_url"].rstrip("/") + "/api/v1"
    headers = {"Authorization": f"Bearer {cfg['token']}"}
    params = {
        "candidate_run_id": args.candidate,
        "epsilon": args.epsilon,
        "judge_epsilon": args.judge_epsilon,
    }
    if args.baseline:
        params["baseline_run_id"] = args.baseline

    url = f"{base}/projects/{args.project}/analytics/regression"
    try:
        resp = httpx.get(url, headers=headers, params=params, timeout=60)
        resp.raise_for_status()
        result = resp.json()
    except Exception as e:
        print(f"ERROR: request failed — {e}")
        return 2

    passed = result.get("passed")

    # No baseline configured → nothing to gate on (not a failure).
    if passed is None:
        print(f"SKIP — {result.get('reason', 'no baseline')}")
        return 0

    print(result.get("verdict", ""))
    # Per-metric table (only the interesting rows).
    for row in result.get("per_metric", []):
        if row["status"] in ("regressed", "dropped", "improved"):
            mark = {"regressed": "✗", "dropped": "✗", "improved": "✓"}[row["status"]]
            print(f"  {mark} {row['metric']:<24} {row['status']:<10} "
                  f"base={row['baseline']} cand={row['candidate']} "
                  f"Δ={row['delta']} (ε={row['epsilon']})")

    if not passed:
        print(f"\nREGRESSION GATE FAILED — {len(result.get('regressed', []))} metric(s) regressed.")
        return 1
    print("\nREGRESSION GATE PASSED.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
