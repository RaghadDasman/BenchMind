"""
Diagnose the ~12% judge parse-failures: which items, which metric, and what the
judge actually emitted instead of a readable 'Score: X.X'. Drives the real fix.

  $env:PYTHONPATH="."; python scripts/inspect_parse_failures.py
"""
from __future__ import annotations
import asyncio, json, os, sys
from pathlib import Path

for s in (sys.stdout, sys.stderr):
    if hasattr(s, "reconfigure"):
        s.reconfigure(encoding="utf-8", errors="replace")

from app.config import get_settings
from app.evaluators.registry import get_evaluators, call_judge_provider, _extract_score

GOLDEN = Path(__file__).resolve().parent.parent / "data" / "calibration" / "judge_golden.json"


async def main():
    s = get_settings()
    items = json.loads(GOLDEN.read_text(encoding="utf-8"))["items"]
    fails = 0
    for it in items:
        ev = get_evaluators([{"metric": it["metric"]}])[0]
        sys_p = ev.system_prompt
        usr_p = ev._build_user_prompt(it["prediction"], it.get("reference"), it.get("context", {}))
        for attempt in range(6):
            try:
                await asyncio.sleep(2.0)
                text = await call_judge_provider(getattr(s, "llm_judge_provider", "groq"),
                                                 sys_p, usr_p, s, os, s.llm_judge_model,
                                                 metric_name=it["metric"])
                break
            except Exception as e:
                if "429" in str(e) and attempt < 5:
                    await asyncio.sleep(10 * (attempt + 1)); continue
                text = f"<error {e}>"; break
        if _extract_score(text or "") is None:
            fails += 1
            print(f"\n[FAIL] metric={it['metric']}  human={it['human_score']}")
            print(f"   prediction: {it['prediction'][:70]!r}")
            print(f"   judge tail: {repr((text or '')[-160:])}")
    print(f"\nTotal parse failures: {fails}/{len(items)}")


if __name__ == "__main__":
    asyncio.run(main())
