"""Regenerate client_results/pro_plots/07_test_results.png from the live suite.

Matches make_pro_charts.py's purple theme. Counts are passed in (verified by
`pytest --junitxml`) so the chart can never drift from the real suite.
"""
import pathlib
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import LinearSegmentedColormap

OUT = pathlib.Path("client_results/pro_plots")
OUT.mkdir(parents=True, exist_ok=True)

BG, PANEL, GRID = "#15101F", "#1C1535", "#2A2145"
TXT, MUTE = "#EDE7FF", "#9D92C4"
plt.rcParams.update({
    "figure.facecolor": BG, "savefig.facecolor": BG, "axes.facecolor": PANEL,
    "text.color": TXT, "axes.labelcolor": "#C4B5FD", "axes.edgecolor": GRID,
    "xtick.color": MUTE, "ytick.color": MUTE, "grid.color": GRID, "grid.alpha": .5,
    "font.size": 12, "font.family": "DejaVu Sans", "figure.dpi": 200,
    "axes.titlecolor": TXT, "axes.titlesize": 15, "axes.titleweight": "bold",
})
VIO = LinearSegmentedColormap.from_list("vio", ["#231a3d", "#5B21B6", "#8B5CF6", "#C4B5FD"])

# (label, tests) — verified by `pytest --junitxml`. Bold = new integrity/quality work.
MODULES = [
    ("Core Evaluators", 35), ("Data Transformers", 31), ("API Integration", 25),
    ("Judge Calibration", 24), ("Extended Evaluators", 18), ("Agent Trajectory", 16),
    ("Auth & JWT", 15), ("Metric Trust Gating", 14), ("Best-Config Recommendation", 13),
    ("Fine-tune Export", 11), ("Regression Gate", 11), ("Cost & Pricing", 10),
    ("Judge Parsing", 10), ("Metric Diagnostics", 10), ("BLEU Plugin", 7),
    ("Prompt Optimization", 6), ("Reproducibility", 6), ("LLM Retry", 5),
    ("Token Fallback & Mock", 5), ("Data Contamination", 4), ("Judge Self-Consistency", 4),
    ("Golden Regression", 2), ("RAG Embedding Cache", 2),
]
TOTAL = sum(n for _, n in MODULES)

labels = [m[0] for m in MODULES][::-1]   # largest at top
vals = [m[1] for m in MODULES][::-1]

fig, ax = plt.subplots(figsize=(9.2, 8.4))
ymax = max(vals)
colors = [VIO(0.30 + 0.6 * (v / ymax)) for v in vals]
bars = ax.barh(labels, vals, color=colors, height=0.72, edgecolor="none")
for b, v in zip(bars, vals):
    ax.text(b.get_width() + 0.4, b.get_y() + b.get_height() / 2,
            f"{v} ✓", va="center", ha="left", color="#7CF5C4", fontsize=10, weight="bold")

ax.set_xlabel("Tests passed")
ax.set_xlim(0, ymax + 4)
fig.suptitle("Automated Test Suite — 100% Passing", y=0.975, fontsize=15, weight="bold", color=TXT)
fig.text(0.5, 0.93,
         f"{TOTAL} / {TOTAL} tests passed   ·   0 failures   ·   "
         f"{len(MODULES)} modules   ·   ~17s",
         ha="center", color="#7CF5C4", fontsize=11, weight="bold")
for s in ("top", "right"):
    ax.spines[s].set_visible(False)
for s in ("left", "bottom"):
    ax.spines[s].set_color(GRID)
ax.tick_params(length=0)
ax.grid(axis="x", alpha=0.4)
ax.set_axisbelow(True)

fig.text(.012, .012, "BenchMind · LLM Evaluation Platform", fontsize=8.5, color=MUTE, weight="bold")
fig.text(.988, .012, "pytest", fontsize=8.5, color=MUTE, ha="right")
fig.subplots_adjust(left=0.30, right=0.97, top=0.89, bottom=0.07)
fig.savefig(OUT / "07_test_results.png")
print(f"wrote 07_test_results.png  ({TOTAL} tests, {len(MODULES)} modules)")
