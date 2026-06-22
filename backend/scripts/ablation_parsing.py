"""
Controlled ablation: does the judge-harness fix (Score-anchored parsing + larger
max_tokens) actually raise agreement with humans, and by how much?

2x2 design on the SAME golden set and the SAME judge calls:
    factor A: max_tokens  256 (old, truncation-prone) vs 512 (new)
    factor B: score parser  OLD (last in-range number) vs NEW (Score:-anchored)

For each item we call the judge once at 256 and once at 512, then apply BOTH
parsers to each text → 4 conditions. Unparsed → 0.5 (the old silent fallback),
applied uniformly so the comparison is fair. We report Cohen's kappa per cell,
averaged over REPEATS runs to expose the small judge's run-to-run noise.

  $env:PYTHONPATH="."; python scripts/ablation_parsing.py
"""
from __future__ import annotations
import asyncio, json, re, sys, os
from pathlib import Path
from statistics import fmean, pstdev

for s in (sys.stdout, sys.stderr):
    if hasattr(s, "reconfigure"):
        s.reconfigure(encoding="utf-8", errors="replace")

from app.config import get_settings
from app.evaluators.registry import get_evaluators, call_judge_provider, _extract_score
from app.services.calibration import calibrate

GOLDEN = Path(__file__).resolve().parent.parent / "data" / "calibration" / "judge_golden.json"
REPEATS = 1                # keep small: free-tier rate limits
SAMPLE_PER_METRIC = 4      # stratified subset to stay under Groq's rate limit
CALL_DELAY_S = 1.5         # spacing between judge calls (rate-limit friendly)

_OLD_PAT = re.compile(r"\b([01](?:\.\d+)?)\b")
def old_extract(text: str):
    for m in reversed(_OLD_PAT.findall(text or "")):
        v = float(m)
        if 0.0 <= v <= 1.0:
            return v
    return None


async def judge_text(item, max_tokens, s):
    ev = get_evaluators([{"metric": item["metric"]}])[0]
    sys_p = ev.system_prompt
    usr_p = ev._build_user_prompt(item["prediction"], item.get("reference"), item.get("context", {}))
    provider = getattr(s, "llm_judge_provider", "groq")
    for attempt in range(5):
        try:
            await asyncio.sleep(CALL_DELAY_S)
            return await call_judge_provider(provider, sys_p, usr_p, s, os, s.llm_judge_model,
                                             max_tokens=max_tokens, metric_name=item["metric"])
        except Exception as e:
            if "429" in str(e) and attempt < 4:
                await asyncio.sleep(8 * (attempt + 1))   # backoff on rate limit
                continue
            raise


def _stratified(items):
    by_metric = {}
    for it in items:
        by_metric.setdefault(it["metric"], []).append(it)
    out = []
    for group in by_metric.values():
        out.extend(group[:SAMPLE_PER_METRIC])
    return out


async def main():
    s = get_settings()
    items = _stratified(json.loads(GOLDEN.read_text(encoding="utf-8"))["items"])
    human = [it["human_score"] for it in items]

    cells = {("256", "OLD"): [], ("256", "NEW"): [], ("512", "OLD"): [], ("512", "NEW"): []}
    print("=" * 70)
    print(f"  ABLATION 2x2 — n={len(items)} items, {REPEATS} repeats (judge=groq, t=0)")
    print("=" * 70)

    for rep in range(REPEATS):
        scored = {k: [] for k in cells}
        for it in items:
            t256 = await judge_text(it, 256, s)
            t512 = await judge_text(it, 512, s)
            scored[("256", "OLD")].append(old_extract(t256 or "") or 0.5)
            scored[("256", "NEW")].append(_extract_score(t256 or "") or 0.5)
            scored[("512", "OLD")].append(old_extract(t512 or "") or 0.5)
            scored[("512", "NEW")].append(_extract_score(t512 or "") or 0.5)
        for k in cells:
            cells[k].append(calibrate(human, scored[k])["cohen_kappa"])
        print(f"  repeat {rep+1} done")

    print("\n  Cohen's kappa per condition (mean ± sd over repeats):")
    print(f"    {'':12}{'OLD parser':>16}{'NEW parser':>16}")
    for mt in ("256", "512"):
        row = []
        for parser in ("OLD", "NEW"):
            ks = [k for k in cells[(mt, parser)] if k is not None]
            row.append(f"{fmean(ks):.3f}±{(pstdev(ks) if len(ks)>1 else 0):.3f}" if ks else "—")
        print(f"    max_tokens={mt:4}{row[0]:>16}{row[1]:>16}")

    def avg(cell):
        ks = [k for k in cells[cell] if k is not None]
        return fmean(ks) if ks else None
    before, after = avg(("256", "OLD")), avg(("512", "NEW"))
    print("\n  Headline (same data, same calls):")
    print(f"    BEFORE fix (256 + OLD parser): kappa = {before:.3f}")
    print(f"    AFTER  fix (512 + NEW parser): kappa = {after:.3f}")
    print(f"    delta = {after-before:+.3f}")
    print("=" * 70)


if __name__ == "__main__":
    asyncio.run(main())
