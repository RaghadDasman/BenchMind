"""يولّد لوحة تحليلية احترافية (ثيم بنفسجي) من نتائج تشغيلَي 70B و8B."""
import pathlib, json
import numpy as np, pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch
from matplotlib.colors import LinearSegmentedColormap
import seaborn as sns

RAW = pathlib.Path("client_results")
OUT = RAW / "pro_plots"
OUT.mkdir(exist_ok=True)
df70 = pd.read_csv(RAW / "run_gpt4omini.csv")   # model A — OpenAI gpt-4o-mini
df8 = pd.read_csv(RAW / "run_8b.csv")            # model B — Groq llama-3.1-8b

# تنظيف: حوّل الأعمدة الرقمية لأرقام (تفاديًا لأي قيمة نصّية شاردة)
_NUM = ["latency_ms", "cost_usd", "metric_exact_match", "metric_token_f1", "metric_rougeL"]
for _d in (df70, df8):
    for _c in _NUM:
        _d[_c] = pd.to_numeric(_d[_c], errors="coerce")
    _d["is_error"] = _d["is_error"].astype(str).str.lower().isin(["true", "1", "yes"])
    # كل المقاييس الآن حتمية وموثوقة (لا حَكَم LLM) — احذف الصفوف غير القابلة للقياس فقط.
    _d.dropna(subset=["metric_token_f1", "metric_exact_match"], inplace=True)

N = len(df70)   # حجم العينة الفعلي (يُعرض في التذييل)

# ── ثيم بنفسجي احترافي ───────────────────────────────────────────────
BG, PANEL, GRID = "#15101F", "#1C1535", "#2A2145"
TXT, MUTE = "#EDE7FF", "#9D92C4"
C70, C8 = "#A78BFA", "#34D3EE"
plt.rcParams.update({
    "figure.facecolor": BG, "savefig.facecolor": BG, "axes.facecolor": PANEL,
    "text.color": TXT, "axes.labelcolor": "#C4B5FD", "axes.edgecolor": GRID,
    "xtick.color": MUTE, "ytick.color": MUTE, "grid.color": GRID, "grid.alpha": .5,
    "font.size": 12, "font.family": "DejaVu Sans", "figure.dpi": 200,
    "axes.titlecolor": TXT, "axes.titlesize": 15, "axes.titleweight": "bold",
})
VIO = LinearSegmentedColormap.from_list("vio", ["#231a3d", "#5B21B6", "#8B5CF6", "#C4B5FD"])
METRICS = [("metric_exact_match", "Exact-Match"),
           ("metric_token_f1", "Token-F1"),
           ("metric_rougeL", "ROUGE-L")]


def style(ax):
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color(GRID)
    ax.tick_params(length=0)


def footer(fig, model="GPT-4o-mini  vs  Llama-3.1-8B"):
    fig.text(.012, .012, "BenchMind · LLM Evaluation Platform",
             fontsize=8.5, color=MUTE, weight="bold")
    fig.text(.988, .012, model + f"   ·   n={N}", fontsize=8.5, color=MUTE, ha="right")


def mean(df, col):
    return float(df[col].mean())


# ── 1) بطاقات KPI ────────────────────────────────────────────────────
kpis = [("Exact-Match", f"{mean(df70,'metric_exact_match'):.0%}", "strict match", C70),
        ("Token-F1", f"{mean(df70,'metric_token_f1'):.3f}", "reference overlap", C70),
        ("ROUGE-L", f"{mean(df70,'metric_rougeL'):.3f}", "longest-subseq overlap", C70),
        ("Avg latency", f"{mean(df70,'latency_ms'):.0f} ms", "per answer", "#34D3EE"),
        ("Cost / 1K", f"${mean(df70,'cost_usd')*1000:.3f}", "1,000 answers", "#34D3EE"),
        ("Error rate", f"{df70['is_error'].mean():.0%}", "failed calls", "#F472B6")]
fig, axes = plt.subplots(2, 3, figsize=(12, 5.4))
fig.suptitle("Evaluation Summary — GPT-4o-mini (OpenAI)", fontsize=18, weight="bold", y=.98)
for ax, (lab, val, sub, col) in zip(axes.ravel(), kpis):
    ax.axis("off")
    ax.add_patch(FancyBboxPatch((.04, .08), .92, .84,
                 boxstyle="round,pad=0.01,rounding_size=0.06",
                 fc=PANEL, ec=col, lw=1.6, mutation_aspect=.5, alpha=.95, transform=ax.transAxes))
    ax.text(.5, .66, val, ha="center", va="center", fontsize=30, weight="bold", color=col, transform=ax.transAxes)
    ax.text(.5, .32, lab, ha="center", fontsize=14, weight="bold", color=TXT, transform=ax.transAxes)
    ax.text(.5, .18, sub, ha="center", fontsize=9.5, color=MUTE, transform=ax.transAxes)
footer(fig, "GPT-4o-mini")
fig.tight_layout(rect=[0, .03, 1, .95])
fig.savefig(OUT / "01_kpi_summary.png", bbox_inches="tight")
plt.close(fig)

# ── 2) مقارنة المقاييس ───────────────────────────────────────────────
fig, ax = plt.subplots(figsize=(11, 5.6))
style(ax)
labels = [l for _, l in METRICS]
x = np.arange(len(labels))
w = .36
v70 = [mean(df70, c) for c, _ in METRICS]
v8 = [mean(df8, c) for c, _ in METRICS]
b1 = ax.bar(x - w / 2, v70, w, label="GPT-4o-mini", color=C70, edgecolor="#1B1430", lw=.5)
b2 = ax.bar(x + w / 2, v8, w, label="Llama-3.1-8B", color=C8, edgecolor="#1B1430", lw=.5)
for b in list(b1) + list(b2):
    ax.text(b.get_x() + b.get_width() / 2, b.get_height() + .015, f"{b.get_height():.2f}",
            ha="center", fontsize=11, weight="bold", color=TXT)
ax.set_xticks(x)
ax.set_xticklabels(labels, fontsize=13, weight="bold")
ax.set_ylim(0, 1.12)
ax.set_ylabel("Score (0–1)")
ax.set_title("Quality Metrics — Model Comparison", pad=14)
ax.yaxis.grid(True)
ax.set_axisbelow(True)
ax.legend(facecolor=PANEL, edgecolor=GRID, labelcolor=TXT, loc="upper right", framealpha=.9)
footer(fig)
fig.tight_layout()
fig.savefig(OUT / "02_model_comparison.png", bbox_inches="tight")
plt.close(fig)

# ── 3) الكفاءة ───────────────────────────────────────────────────────
fig, (a1, a2) = plt.subplots(1, 2, figsize=(12, 5))
for ax in (a1, a2):
    style(ax)
    ax.yaxis.grid(True)
    ax.set_axisbelow(True)
models = ["GPT-4o-mini", "Llama-3.1-8B"]
cols = [C70, C8]
lat = [mean(df70, "latency_ms"), mean(df8, "latency_ms")]
cost = [mean(df70, "cost_usd") * 1000, mean(df8, "cost_usd") * 1000]
for ax, vals, title, unit, fmt in [(a1, lat, "Average Latency", "ms", "{:.0f}"),
                                    (a2, cost, "Cost per 1,000 Answers", "USD", "${:.3f}")]:
    bars = ax.bar(models, vals, color=cols, width=.55, edgecolor="#1B1430")
    for b, v in zip(bars, vals):
        ax.text(b.get_x() + b.get_width() / 2, b.get_height(), fmt.format(v),
                ha="center", va="bottom", fontsize=12, weight="bold", color=TXT)
    ax.set_title(title, pad=12)
    ax.set_ylabel(unit)
    ax.margins(y=.18)
    ax.set_xticklabels(models, fontsize=11, weight="bold")
fig.suptitle("Operational Efficiency", fontsize=17, weight="bold", y=1.0)
a1.text(0.5, -0.18, "⚠ 8B latency reflects Groq FREE-TIER throttling under load; "
        "an isolated 8B call is ~0.7 s. Not an intrinsic model-speed comparison.",
        transform=a1.transAxes, ha="center", fontsize=8, color=MUTE, style="italic")
footer(fig)
fig.tight_layout()
fig.savefig(OUT / "03_efficiency.png", bbox_inches="tight")
plt.close(fig)

# ── 4) توزيع الدرجات ─────────────────────────────────────────────────
long = []
for df, m in [(df70, "GPT-4o-mini"), (df8, "Llama-3.1-8B")]:
    for c, l in METRICS:
        for v in df[c]:
            if pd.notna(v):  # تخطّي درجات الحَكَم غير المتاحة
                long.append({"Metric": l, "Score": v, "Model": m})
L = pd.DataFrame(long)
fig, ax = plt.subplots(figsize=(11, 5.8))
style(ax)
sns.violinplot(data=L, x="Metric", y="Score", hue="Model", ax=ax, palette=[C70, C8],
               inner=None, cut=0, linewidth=1, saturation=.9, alpha=.55)
sns.stripplot(data=L, x="Metric", y="Score", hue="Model", ax=ax, palette=[C70, C8],
              dodge=True, size=5, edgecolor="#15101F", linewidth=.4, jitter=.12)
h, l = ax.get_legend_handles_labels()
ax.legend(h[:2], l[:2], facecolor=PANEL, edgecolor=GRID, labelcolor=TXT, loc="lower left", framealpha=.9)
ax.set_ylim(-.05, 1.08)
ax.set_title("Per-Answer Score Distribution", pad=14)
ax.set_xlabel("")
ax.set_xticklabels([l for _, l in METRICS], fontsize=13, weight="bold")
ax.yaxis.grid(True)
ax.set_axisbelow(True)
footer(fig)
fig.tight_layout()
fig.savefig(OUT / "04_distributions.png", bbox_inches="tight")
plt.close(fig)

# ── 5) خريطة حرارية لكل سؤال ─────────────────────────────────────────
# أول 18 سؤالاً فقط (خريطة 100 صف غير قابلة للقراءة)
_hd_src = df70.head(18)
hd = _hd_src[[c for c, _ in METRICS]].copy()
hd.columns = [l for _, l in METRICS]
hd.index = [(q[:34] + "…") if len(q) > 34 else q for q in _hd_src["input"]]
import matplotlib.patheffects as pe
fig, ax = plt.subplots(figsize=(9.5, 7))
sns.heatmap(hd, annot=True, fmt=".2f", cmap=VIO, vmin=0, vmax=1, linewidths=2, linecolor=BG,
            mask=hd.isna(), cbar_kws={"label": "Score", "shrink": .7},
            annot_kws={"weight": "bold", "size": 12}, ax=ax)
# أرقام بيضاء بحدّ داكن لتكون واضحة على الخلايا الداكنة والفاتحة معًا
for txt in ax.texts:
    txt.set_color("#FFFFFF")
    txt.set_path_effects([pe.withStroke(linewidth=2.6, foreground="#120A22")])
ax.set_facecolor("#0E0A18")
fig.text(.5, .045, f"First 18 of {N} questions · all metrics deterministic (no LLM judge)",
         ha="center", fontsize=8.5, color=MUTE, style="italic")
ax.set_title("Per-Question Scores — GPT-4o-mini", pad=14, color=TXT, weight="bold", fontsize=15)
ax.tick_params(colors=MUTE)
plt.setp(ax.get_yticklabels(), rotation=0, fontsize=9.5, color=TXT)
plt.setp(ax.get_xticklabels(), fontsize=12, weight="bold", color=TXT)
footer(fig, "GPT-4o-mini")
fig.tight_layout()
fig.savefig(OUT / "05_heatmap.png", bbox_inches="tight")
plt.close(fig)

# ── 6) رادار ─────────────────────────────────────────────────────────
labs = [l for _, l in METRICS]
ang = np.linspace(0, 2 * np.pi, len(labs), endpoint=False).tolist()
ang += ang[:1]
fig = plt.figure(figsize=(7.5, 7))
ax = plt.subplot(111, polar=True)
ax.set_facecolor(PANEL)
for df, m, col in [(df70, "GPT-4o-mini", C70), (df8, "Llama-3.1-8B", C8)]:
    vals = [mean(df, c) for c, _ in METRICS]
    vals += vals[:1]
    ax.plot(ang, vals, color=col, lw=2.5, label=m)
    ax.fill(ang, vals, color=col, alpha=.18)
ax.set_xticks(ang[:-1])
ax.set_xticklabels(labs, fontsize=13, weight="bold", color=TXT)
ax.set_ylim(0, 1)
ax.set_yticks([.25, .5, .75, 1])
ax.set_yticklabels(["0.25", "0.50", "0.75", "1.0"], color=MUTE, fontsize=9)
ax.grid(color=GRID)
ax.spines["polar"].set_color(GRID)
ax.set_title("Model Capability Radar", pad=24, fontsize=16, weight="bold", color=TXT)
ax.legend(loc="upper right", bbox_to_anchor=(1.18, 1.12),
          facecolor=PANEL, edgecolor=GRID, labelcolor=TXT)
footer(fig)
fig.savefig(OUT / "06_radar.png", bbox_inches="tight")
plt.close(fig)

print("=== generated ===")
for p in sorted(OUT.glob("*.png")):
    print("  ", p.name, f"({p.stat().st_size // 1024} KB)")
