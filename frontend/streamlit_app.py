"""
BenchMind — واجهة Streamlit / Streamlit UI
منصّة تقييم نماذج اللغة الكبيرة. عربي/إنجليزي، بدرجات البنفسجي.

تشغيل:  streamlit run streamlit_app.py
تتطلب أن يكون الباك اند يعمل على http://localhost:8000
"""
from __future__ import annotations

import streamlit as st

import api
import i18n
import persist
from i18n import t

st.set_page_config(
    page_title="BenchMind",
    layout="wide",
    initial_sidebar_state="expanded",
)

# اللغة الافتراضية
st.session_state.setdefault("lang", i18n.DEFAULT_LANG)

# ─────────────────────────────────────────────────────────────────────────────
# نظام الألوان — درجات البنفسجي
# ─────────────────────────────────────────────────────────────────────────────
VIOLET = {
    "100": "#EDE9FE", "300": "#C4B5FD", "400": "#A78BFA", "500": "#8B5CF6",
    "600": "#7C3AED", "700": "#6D28D9", "800": "#5B21B6", "900": "#4C1D95",
}

_PALETTE = (
    ":root{"
    f"--v100:{VIOLET['100']};--v300:{VIOLET['300']};--v400:{VIOLET['400']};"
    f"--v500:{VIOLET['500']};--v600:{VIOLET['600']};--v700:{VIOLET['700']};"
    f"--v800:{VIOLET['800']};--v900:{VIOLET['900']};"
    "}"
)

_FONTS = (
    "@import url('https://fonts.googleapis.com/css2?"
    "family=El+Messiri:wght@500;600;700&family=Tajawal:wght@300;400;500;700"
    "&family=Inter:wght@400;500;600;700&display=swap');"
)

_CSS = """
* { font-family: 'Tajawal', 'Inter', -apple-system, sans-serif; }

.stApp {
  background:
    radial-gradient(1100px 560px at 12% -8%, rgba(124,58,237,.22), transparent 58%),
    radial-gradient(900px 480px at 105% 4%, rgba(167,139,250,.14), transparent 55%),
    #120D1F;
}

/* نُخفي القائمة والفوتر فقط — ونُبقي الشريط العلوي (فيه زر فتح/طي الجانبي) */
#MainMenu, footer { visibility: hidden; height: 0; }
header[data-testid="stHeader"] { background: transparent; }
/* ضمان بقاء زر التحكم بالشريط الجانبي ظاهرًا دائمًا */
[data-testid="stSidebarCollapseButton"], [data-testid="stSidebarCollapsedControl"] {
  visibility: visible !important; opacity: 1 !important;
}

.block-container { max-width: 1200px; padding-top: 2rem; padding-bottom: 4rem; }

h1, h2, h3, h4 {
  font-family: 'El Messiri', 'Inter', serif !important;
  color: #F3EEFF; letter-spacing: .3px;
}

section[data-testid="stSidebar"] {
  background: linear-gradient(180deg, #1A1430 0%, #130E24 100%);
  border-inline-end: 1px solid rgba(167,139,250,.14);
}
section[data-testid="stSidebar"] .block-container { padding-top: 1.4rem; }

.bm-brand { padding: .2rem .2rem .4rem; }
.bm-brand .logo {
  font-family: 'El Messiri', 'Inter', serif; font-size: 1.7rem; font-weight: 700;
  letter-spacing: .5px; line-height: 1.1;
  color: #F3EEFF;  /* احتياط: يظهر إذا لم يدعم المتصفح قص التدرّج */
  background: linear-gradient(90deg, #FFFFFF 0%, var(--v300) 100%);
  -webkit-background-clip: text; background-clip: text;
  -webkit-text-fill-color: transparent;
}
.bm-brand .sub {
  font-size: .68rem; letter-spacing: .24em; color: var(--v400);
  opacity: .75; margin-top: .25rem;
}
.bm-rule {
  height: 1px; margin: .9rem 0;
  background: linear-gradient(90deg, transparent, rgba(167,139,250,.45), transparent);
}
.bm-userline { font-size: .82rem; color: #B9AEDC; opacity: .85; padding: .1rem .2rem; }

section[data-testid="stSidebar"] div[role="radiogroup"] { gap: .18rem; }
section[data-testid="stSidebar"] div[role="radiogroup"] > label {
  padding: .55rem .8rem; border-radius: 10px; cursor: pointer;
  transition: all .16s ease; border-inline-start: 2px solid transparent;
}
/* تصغير دائرة الراديو وتلوينها بدل إخفائها (الإخفاء كان يخفي النص في بعض النسخ) */
section[data-testid="stSidebar"] div[role="radiogroup"] input { accent-color: var(--v500); }
section[data-testid="stSidebar"] div[role="radiogroup"] > label:hover {
  background: rgba(124,58,237,.10);
}
section[data-testid="stSidebar"] div[role="radiogroup"] > label:has(input:checked) {
  background: linear-gradient(90deg, rgba(124,58,237,.22), rgba(124,58,237,.02));
  border-inline-start: 2px solid var(--v400);
}
section[data-testid="stSidebar"] div[role="radiogroup"] > label p {
  font-size: .95rem; font-weight: 500; color: #CFC6EA;
}
section[data-testid="stSidebar"] div[role="radiogroup"] > label:has(input:checked) p {
  color: #F3EEFF; font-weight: 700;
}

.bm-hero {
  position: relative; overflow: hidden;
  background: linear-gradient(135deg, rgba(124,58,237,.12), rgba(18,13,31,.35));
  border: 1px solid rgba(167,139,250,.18); border-radius: 20px;
  padding: 1.9rem 2.1rem; margin-bottom: 1.6rem;
  box-shadow: 0 24px 60px -28px rgba(76,29,149,.65);
}
.bm-hero::before {
  content: ''; position: absolute; top: 0; inset-inline: 0; height: 2px;
  background: linear-gradient(90deg, transparent, var(--v500), transparent);
}
.bm-eyebrow {
  font-size: .72rem; letter-spacing: .26em; text-transform: uppercase;
  color: var(--v400); opacity: .85; margin-bottom: .35rem;
}
.bm-hero h1 { margin: 0; font-size: 2rem; }
.bm-hero p  { margin: .45rem 0 0; color: var(--v300); opacity: .85; font-size: .98rem; }

.bm-card {
  background: rgba(255,255,255,.025);
  border: 1px solid rgba(167,139,250,.15); border-radius: 16px;
  padding: 1.15rem 1.35rem; margin-bottom: .8rem;
  transition: all .18s ease; backdrop-filter: blur(6px);
}
.bm-card:hover {
  border-color: rgba(167,139,250,.38);
  background: rgba(124,58,237,.06); transform: translateY(-1px);
}
.bm-card .t {
  font-family: 'El Messiri', 'Inter', serif; font-size: 1.1rem; font-weight: 600; color: #F1EBFF;
}
.bm-card .m { color: #C9BFE6; opacity: .72; font-size: .86rem; margin-top: .25rem; }
.bm-card .id {
  color: #8E83B3; font-size: .72rem; font-family: monospace;
  direction: ltr; display: inline-block; margin-top: .35rem;
}

.bm-badge {
  display: inline-flex; align-items: center; gap: .4rem;
  padding: .2rem .7rem; border-radius: 999px;
  font-size: .74rem; font-weight: 600; vertical-align: middle;
}
.bm-dot { width: 7px; height: 7px; border-radius: 50%; }

div[data-testid="stMetric"] {
  background: rgba(255,255,255,.025);
  border: 1px solid rgba(167,139,250,.15); border-radius: 16px;
  padding: 1.05rem 1.2rem;
}
div[data-testid="stMetricLabel"] p { color: #B9AEDC; font-weight: 500; }
div[data-testid="stMetricValue"] {
  color: var(--v300); font-family: 'El Messiri', 'Inter', serif; font-weight: 700;
}

.stButton > button, .stDownloadButton > button, .stFormSubmitButton > button {
  background: linear-gradient(135deg, var(--v600), var(--v800));
  color: #fff; border: 1px solid rgba(196,181,253,.22);
  border-radius: 12px; font-weight: 600; letter-spacing: .01em;
  padding: .55rem 1.25rem; transition: all .18s ease;
  box-shadow: 0 10px 28px -12px rgba(124,58,237,.75);
}
.stButton > button:hover, .stDownloadButton > button:hover,
.stFormSubmitButton > button:hover {
  transform: translateY(-1px); filter: brightness(1.08);
  box-shadow: 0 14px 34px -12px rgba(124,58,237,.9);
}

/* الزر الشبحي — يُستخدم فقط للغة غير النشطة (type="primary") */
.stButton > button[kind="primary"] {
  background: transparent; color: #C9BFE6;
  border: 1px solid rgba(167,139,250,.3); box-shadow: none;
}
.stButton > button[kind="primary"]:hover {
  background: rgba(124,58,237,.12); border-color: var(--v400);
  color: #FFFFFF; box-shadow: none; transform: none;
}

.stTextInput input, .stTextArea textarea, .stNumberInput input {
  background: rgba(255,255,255,.03) !important;
  border: 1px solid rgba(167,139,250,.18) !important;
  border-radius: 10px !important; color: #EDE7FF !important;
}
.stTextInput input:focus, .stTextArea textarea:focus, .stNumberInput input:focus {
  border-color: var(--v500) !important;
  box-shadow: 0 0 0 2px rgba(139,92,246,.2) !important;
}
div[data-baseweb="select"] > div {
  background: rgba(255,255,255,.03) !important;
  border: 1px solid rgba(167,139,250,.18) !important; border-radius: 10px !important;
}

div[data-testid="stExpander"] {
  border: 1px solid rgba(167,139,250,.14); border-radius: 14px;
  background: rgba(255,255,255,.018); overflow: hidden;
}
div[data-testid="stExpander"] summary:hover { color: var(--v300); }

.stTabs [data-baseweb="tab-list"] { gap: .4rem; }
.stTabs [data-baseweb="tab"] { font-weight: 600; }
.stTabs [aria-selected="true"] { color: var(--v300) !important; }
.stTabs [data-baseweb="tab-highlight"] { background: var(--v500); }

.stProgress > div > div > div { background: linear-gradient(90deg, var(--v600), var(--v400)); }
.stDataFrame { border: 1px solid rgba(167,139,250,.14); border-radius: 12px; }

/* ── مؤشّر التشغيل: دائرة سبينر بنفسجية فقط (بدون كلمة Stop) ─────────────── */
[data-testid="stStatusWidget"] {
  display: flex !important; align-items: center; justify-content: center;
  background: rgba(30,23,51,.85) !important;
  border: 1px solid rgba(167,139,250,.28) !important;
  border-radius: 50% !important; backdrop-filter: blur(8px);
  width: 30px !important; height: 30px !important; padding: 0 !important;
  box-shadow: 0 8px 22px -12px rgba(124,58,237,.6) !important;
  overflow: hidden;
}
/* إخفاء أيقونة Streamlit والنص (Running / Stop) — تبقى الدائرة فقط */
[data-testid="stStatusWidget"] svg, [data-testid="stStatusWidget"] img { display: none !important; }
[data-testid="stStatusWidget"] label, [data-testid="stStatusWidget"] span,
[data-testid="stStatusWidget"] button {
  font-size: 0 !important; color: transparent !important;
  background: transparent !important; border: 0 !important; padding: 0 !important;
}
[data-testid="stStatusWidget"]::before {
  content: ''; position: absolute; width: 15px; height: 15px;
  border: 2px solid rgba(167,139,250,.3); border-top-color: var(--v400);
  border-radius: 50%; animation: bm-spin .7s linear infinite; pointer-events: none;
}

/* سبينر st.spinner بالبنفسجي */
[data-testid="stSpinner"] i, [data-testid="stSpinner"] > div > div {
  border-top-color: var(--v400) !important; border-right-color: var(--v500) !important;
}
[data-testid="stSpinner"] p { color: var(--v300) !important; font-weight: 500; }

@keyframes bm-spin { to { transform: rotate(360deg); } }

::-webkit-scrollbar { width: 10px; height: 10px; }
::-webkit-scrollbar-thumb { background: rgba(124,58,237,.4); border-radius: 8px; }
::-webkit-scrollbar-thumb:hover { background: rgba(124,58,237,.6); }
::-webkit-scrollbar-track { background: transparent; }

code, pre, .stCode { direction: ltr; text-align: left; }

/* ── صفحة الدخول: شعار + عبارة + شارات مزايا ──────────────────────────────── */
.bm-auth { text-align: center; margin: .4rem 0 1.2rem; }
.bm-auth .mark {
  width: 58px; height: 58px; margin: 0 auto .7rem; border-radius: 18px;
  display: flex; align-items: center; justify-content: center; font-size: 1.7rem;
  background: linear-gradient(135deg, var(--v500), var(--v800));
  box-shadow: 0 16px 40px -16px rgba(124,58,237,.85);
  border: 1px solid rgba(196,181,253,.35);
}
.bm-auth .name {
  font-family: 'El Messiri','Inter',serif; font-size: 2.1rem; font-weight: 700;
  background: linear-gradient(90deg,#FFFFFF, var(--v300));
  -webkit-background-clip: text; background-clip: text; -webkit-text-fill-color: transparent;
}
.bm-auth .tag { color: var(--v300); opacity: .82; font-size: .98rem; margin-top: .2rem; }
.bm-feats { display: flex; flex-wrap: wrap; gap: .45rem; justify-content: center; margin-top: 1rem; }
.bm-feat {
  font-size: .76rem; color: #CFC6EA; padding: .28rem .7rem; border-radius: 999px;
  background: rgba(124,58,237,.10); border: 1px solid rgba(167,139,250,.22);
}

/* ── بطاقات مؤشرات KPI (أيقونة + لون مميّز) ───────────────────────────────── */
.bm-kpi {
  position: relative; overflow: hidden;
  background: rgba(255,255,255,.025); border: 1px solid rgba(167,139,250,.15);
  border-radius: 16px; padding: 1.05rem 1.2rem; height: 100%;
  transition: all .18s ease;
}
.bm-kpi:hover { border-color: rgba(167,139,250,.4); transform: translateY(-1px); }
.bm-kpi::before {
  content: ''; position: absolute; inset-inline-start: 0; top: 0; bottom: 0; width: 3px;
  background: var(--kpi, var(--v500));
}
.bm-kpi .ic {
  width: 34px; height: 34px; border-radius: 10px; display: inline-flex;
  align-items: center; justify-content: center; font-size: 1.05rem; margin-bottom: .55rem;
  background: color-mix(in srgb, var(--kpi, var(--v500)) 16%, transparent);
}
.bm-kpi .lbl { color: #B9AEDC; font-weight: 500; font-size: .82rem; }
.bm-kpi .val {
  color: #F3EEFF; font-family: 'El Messiri','Inter',serif; font-weight: 700;
  font-size: 1.5rem; line-height: 1.25; margin-top: .1rem;
}

/* ── الحالات الفارغة الودية ───────────────────────────────────────────────── */
.bm-empty {
  text-align: center; padding: 2.4rem 1.5rem; margin: .4rem 0;
  border: 1px dashed rgba(167,139,250,.28); border-radius: 18px;
  background: radial-gradient(120% 90% at 50% 0%, rgba(124,58,237,.08), transparent 70%);
}
.bm-empty .ic { font-size: 2.6rem; opacity: .9; }
.bm-empty .ti { color: #F1EBFF; font-weight: 700; font-size: 1.1rem; margin-top: .55rem; }
.bm-empty .ds { color: #B9AEDC; opacity: .82; font-size: .9rem; margin-top: .3rem; }
"""


def inject_theme() -> None:
    """يحقن الثيم مع اتجاه (RTL/LTR) حسب اللغة المختارة.

    مهم: الاتجاه يُطبَّق على حاويات المحتوى الداخلية فقط (.block-container)،
    وليس على .stApp أو <section> الهيكلي — لأن ذلك يكسر حساب عرض الشريط الجانبي.
    """
    direction = "rtl" if i18n.is_rtl() else "ltr"
    align = "right" if i18n.is_rtl() else "left"
    dir_css = (
        ".block-container,"
        "section[data-testid='stSidebar'] .block-container,"
        "section[data-testid='stSidebar'] [data-testid='stSidebarUserContent']"
        f"{{ direction: {direction}; text-align: {align}; }}"
    )
    st.markdown(f"<style>{_FONTS}{_PALETTE}{_CSS}{dir_css}</style>", unsafe_allow_html=True)


# ─────────────────────────────────────────────────────────────────────────────
# ثوابت
# ─────────────────────────────────────────────────────────────────────────────
STATUS_META = {
    "completed":  ("#34D399", "st_completed"),
    "processing": ("#A78BFA", "st_processing"),
    "pending":    ("#C4B5FD", "st_pending"),
    "failed":     ("#F87171", "st_failed"),
    "cancelled":  ("#9CA3AF", "st_cancelled"),
}

TASK_TYPES = [
    "QA_TRUTHFULNESS", "QA_MULTIHOP", "SUMMARIZATION", "ALIGNMENT",
    "PREFERENCE_RLHF", "OPEN_QA", "RAG_GROUNDED_QA", "CLASSIFICATION",
    "INSTRUCTION_FOLLOWING", "MULTI_TURN", "TOOL_USAGE",
]
PROVIDERS = ["groq", "openai", "anthropic", "huggingface", "ollama", "custom", "mock"]


# ─────────────────────────────────────────────────────────────────────────────
# مكوّنات عرض
# ─────────────────────────────────────────────────────────────────────────────

def page_header(eyebrow: str, title: str, subtitle: str = "",
                scope: str = "", scope_color: str = "") -> None:
    sub = f'<p>{subtitle}</p>' if subtitle else ""
    chip = ""
    if scope:
        c = scope_color or "#60A5FA"
        chip = (f'<div style="margin-top:.85rem">'
                f'<span style="font-size:.72rem; font-weight:700; padding:.22rem .75rem; '
                f'border-radius:999px; background:{c}1f; color:{c}; border:1px solid {c}55; '
                f'letter-spacing:.02em">{scope}</span></div>')
    st.markdown(
        f'<div class="bm-hero"><div class="bm-eyebrow">{eyebrow}</div>'
        f'<h1>{title}</h1>{sub}{chip}</div>',
        unsafe_allow_html=True,
    )


def badge(text: str, color: str) -> str:
    return (f'<span class="bm-badge" style="background:{color}1a;color:{color};'
            f'border:1px solid {color}40">{text}</span>')


def status_badge(status: str) -> str:
    color, key = STATUS_META.get(status, (VIOLET["400"], None))
    label = t(key) if key else (status or "—")
    return (f'<span class="bm-badge" style="background:{color}1a;color:{color};'
            f'border:1px solid {color}40">'
            f'<span class="bm-dot" style="background:{color}"></span>{label}</span>')


def card(title_html: str, meta_html: str = "", id_value: str = "") -> None:
    # id_value kept for call-site compatibility but intentionally NOT shown:
    # users of a platform shouldn't see raw UUIDs. Technical IDs live only in
    # the opt-in "Identifiers" expander on the runs page.
    meta = f'<div class="m">{meta_html}</div>' if meta_html else ""
    st.markdown(
        f'<div class="bm-card"><div class="t">{title_html}</div>{meta}</div>',
        unsafe_allow_html=True,
    )


def run_label(r: dict, idx=None) -> str:
    """A human label for a run (model + date) instead of a raw UUID. `idx`
    (1-based) is prefixed to keep selectbox labels unique across same-model runs."""
    model = r.get("model_name") or t("a_run")
    created = (r.get("created_at") or "")[:16].replace("T", " ")
    label = f"{model} · {created}" if created else model
    return f"#{idx} · {label}" if idx is not None else label


def bm_bar(labels, values, *, value_fmt="{:.2f}", color=None,
           horizontal=True, height=None) -> None:
    """Clean, readable bar chart (plotly) with value labels and no heavy grid —
    replaces the default st.bar_chart look. Falls back to st.bar_chart on error."""
    color = color or VIOLET["400"]
    vals = [float(v or 0) for v in values]
    labs = [str(l) for l in labels]
    try:
        import plotly.graph_objects as go
        text = [value_fmt.format(v) for v in vals]
        maxv = max(vals) if vals else 1
        common = dict(marker=dict(color=color, line=dict(width=0)),
                      text=text, hovertemplate="%{x}<extra></extra>"
                      if horizontal else "%{y}<extra></extra>")
        if horizontal:
            fig = go.Figure(go.Bar(x=vals, y=labs, orientation="h",
                                   textposition="outside",
                                   textfont=dict(color="#E6E0F7", size=12),
                                   width=0.62, **common))
            fig.update_layout(
                height=height or max(150, 44 * len(labs) + 50),
                xaxis=dict(range=[0, maxv * 1.18], visible=False),
                yaxis=dict(autorange="reversed", showgrid=False,
                           tickfont=dict(color="#CFC6EA", size=12)),
            )
        else:
            fig = go.Figure(go.Bar(x=labs, y=vals,
                                   textposition="outside",
                                   textfont=dict(color="#E6E0F7", size=11),
                                   width=0.6, **common))
            fig.update_layout(
                height=height or 300,
                yaxis=dict(range=[0, maxv * 1.2], visible=False),
                xaxis=dict(showgrid=False, tickfont=dict(color="#CFC6EA", size=11)),
            )
        fig.update_layout(margin=dict(l=8, r=36, t=10, b=10), bargap=0.35,
                          showlegend=False, paper_bgcolor="rgba(0,0,0,0)",
                          plot_bgcolor="rgba(0,0,0,0)")
        st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})
    except Exception:
        import pandas as pd
        st.bar_chart(pd.DataFrame({"_l": labs, "_v": vals}).set_index("_l")["_v"],
                     color=color)


# Distinct, theme-friendly palette for multi-series charts (radar / overlays).
SERIES_COLORS = ["#A78BFA", "#34D399", "#60A5FA", "#FBBF24",
                 "#F472B6", "#22D3EE", "#FB923C", "#A3E635"]


def _rgba(hexc: str, a: float) -> str:
    h = hexc.lstrip("#")
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return f"rgba({r},{g},{b},{a})"


def _polar_layout(height: int, legend: bool):
    return dict(
        polar=dict(
            radialaxis=dict(range=[0, 1], gridcolor="rgba(167,139,250,0.2)",
                            tickfont=dict(color="#8E83B3", size=10)),
            angularaxis=dict(gridcolor="rgba(167,139,250,0.2)",
                             tickfont=dict(color="#CFC6EA", size=11)),
            bgcolor="rgba(0,0,0,0)"),
        paper_bgcolor="rgba(0,0,0,0)", height=height,
        margin=dict(l=60, r=60, t=30, b=30), showlegend=legend,
        legend=dict(font=dict(color="#CFC6EA", size=11), orientation="h",
                    yanchor="bottom", y=-0.18, xanchor="center", x=0.5))


def bm_radar(categories, series, *, height=420) -> bool:
    """Radar/spider chart. `series` = list of (name, values, color). Overlays
    multiple series (e.g. models) on shared axes. Returns False on failure so
    callers can fall back to bars."""
    try:
        import plotly.graph_objects as go
        cats = list(categories) + [categories[0]]
        fig = go.Figure()
        for name, vals, color in series:
            r = [float(v or 0) for v in vals] + [float(vals[0] or 0)]
            fig.add_trace(go.Scatterpolar(
                r=r, theta=cats, name=name, fill="toself",
                line=dict(color=color, width=2), fillcolor=_rgba(color, 0.14),
                hovertemplate="%{theta}: %{r:.2f}<extra>" + name + "</extra>"))
        fig.update_layout(**_polar_layout(height, legend=len(series) > 1))
        st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})
        return True
    except Exception:
        return False


def bm_area(labels, values, *, value_fmt="{:.2f}", color=None, height=300) -> None:
    """Filled area/line — the right shape for a time series (e.g. daily spend)."""
    color = color or VIOLET["500"]
    vals = [float(v or 0) for v in values]
    try:
        import plotly.graph_objects as go
        fig = go.Figure(go.Scatter(
            x=list(labels), y=vals, mode="lines+markers", fill="tozeroy",
            line=dict(color=color, width=2.5, shape="spline"),
            fillcolor=_rgba(color, 0.18), marker=dict(color=color, size=6),
            hovertemplate="%{x}: " + value_fmt.replace("{:", "%{y:").rstrip("}") + "}<extra></extra>"))
        fig.update_layout(
            height=height, margin=dict(l=10, r=20, t=10, b=10),
            paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
            xaxis=dict(showgrid=False, tickfont=dict(color="#CFC6EA", size=11)),
            yaxis=dict(showgrid=True, gridcolor="rgba(167,139,250,0.12)",
                       tickfont=dict(color="#8E83B3", size=10), rangemode="tozero"),
            showlegend=False)
        st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})
    except Exception:
        bm_bar(labels, vals, value_fmt=value_fmt, color=color, horizontal=False)


def bm_donut(labels, values, *, value_fmt="{:.4f}", color_seq=None, height=300) -> None:
    """Donut chart — share of a whole (e.g. cost split across models)."""
    color_seq = color_seq or SERIES_COLORS
    vals = [float(v or 0) for v in values]
    try:
        import plotly.graph_objects as go
        fig = go.Figure(go.Pie(
            labels=list(labels), values=vals, hole=0.58, sort=False,
            marker=dict(colors=color_seq[:len(vals)],
                        line=dict(color="rgba(18,13,31,0.6)", width=2)),
            textinfo="percent", textfont=dict(color="#1A1430", size=12),
            hovertemplate="%{label}: " + value_fmt.replace("{:", "%{value:").rstrip("}") + "} (%{percent})<extra></extra>"))
        fig.update_layout(
            height=height, margin=dict(l=10, r=10, t=10, b=10),
            paper_bgcolor="rgba(0,0,0,0)",
            legend=dict(font=dict(color="#CFC6EA", size=11)))
        st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})
    except Exception:
        bm_bar(labels, vals, value_fmt=value_fmt, color=color_seq[0])


def bm_diverging(labels, values, *, value_fmt="{:+.3f}", height=None) -> None:
    """Diverging horizontal bars: green for ≥0 (improved), red for <0 (regressed).
    Ideal for per-metric deltas (candidate − baseline)."""
    vals = [float(v or 0) for v in values]
    labs = [str(l) for l in labels]
    try:
        import plotly.graph_objects as go
        colors = ["#34D399" if v >= 0 else "#F87171" for v in vals]
        text = [value_fmt.format(v) for v in vals]
        m = max((abs(v) for v in vals), default=1) or 1
        fig = go.Figure(go.Bar(
            x=vals, y=labs, orientation="h", marker=dict(color=colors),
            text=text, textposition="outside",
            textfont=dict(color="#E6E0F7", size=12), width=0.6,
            hovertemplate="%{y}: %{x:+.3f}<extra></extra>"))
        fig.update_layout(
            height=height or max(150, 44 * len(labs) + 50),
            margin=dict(l=8, r=40, t=10, b=10), bargap=0.35, showlegend=False,
            paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
            xaxis=dict(range=[-m * 1.25, m * 1.25], zeroline=True,
                       zerolinecolor="rgba(167,139,250,0.35)", visible=False),
            yaxis=dict(autorange="reversed", showgrid=False,
                       tickfont=dict(color="#CFC6EA", size=12)))
        st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})
    except Exception:
        bm_bar(labels, vals, value_fmt=value_fmt)


def kpi_card(container, icon: str, label: str, value: str, color: str) -> None:
    """A styled KPI card (icon + accent colour) — a richer replacement for st.metric."""
    container.markdown(
        f'<div class="bm-kpi" style="--kpi:{color}">'
        f'<div class="ic">{icon}</div>'
        f'<div class="lbl">{label}</div>'
        f'<div class="val">{value}</div></div>',
        unsafe_allow_html=True)


def scope_pill(label: str, color: str) -> str:
    """A small inline pill marking a section's data scope (workspace vs project)."""
    return (f'<span style="font-size:.64rem; font-weight:700; padding:.12rem .55rem; '
            f'border-radius:999px; background:{color}1f; color:{color}; '
            f'border:1px solid {color}44; margin-inline-start:.5rem; '
            f'vertical-align:middle; letter-spacing:.03em">{label}</span>')


SCOPE_WS = "#60A5FA"      # workspace-wide data
SCOPE_PROJ = "#A78BFA"    # current-project data


def section(title: str, scope_label: str = "", scope_color: str = SCOPE_WS) -> None:
    pill = scope_pill(scope_label, scope_color) if scope_label else ""
    st.markdown(f"### {title} {pill}", unsafe_allow_html=True)


def empty_state(icon: str, title: str, desc: str = "") -> None:
    """Friendly empty state (icon + title + guidance) instead of a bare st.info."""
    ds = f'<div class="ds">{desc}</div>' if desc else ""
    st.markdown(
        f'<div class="bm-empty"><div class="ic">{icon}</div>'
        f'<div class="ti">{title}</div>{ds}</div>',
        unsafe_allow_html=True)


def language_toggle(prefix: str = "lang", compact: bool = False) -> None:
    """مبدّل لغة مقسّم أنيق (العربية | English): النشط ممتلئ، والآخر شبحي."""
    codes = list(i18n.LANGS)
    current = st.session_state.get("lang", i18n.DEFAULT_LANG)
    # compact: أزرار صغيرة مع مساحة فارغة (لأعلى صفحة الدخول)
    cols = (st.columns([1, 1, 3]) if compact else st.columns(len(codes)))
    for col, code in zip(cols, codes):
        active = code == current
        if col.button(i18n.LANGS[code], key=f"{prefix}_{code}",
                      type="secondary" if active else "primary",
                      width="stretch") and not active:
            st.session_state["lang"] = code
            st.rerun()


# ─────────────────────────────────────────────────────────────────────────────
# تسجيل الدخول / إنشاء حساب
# ─────────────────────────────────────────────────────────────────────────────

def auth_screen():
    with st.sidebar:
        st.markdown(
            '<div class="bm-brand"><div class="logo">BenchMind</div>'
            f'<div class="sub">{t("brand_sub")}</div></div>'
            '<div class="bm-rule"></div>', unsafe_allow_html=True)
        st.markdown(f"**{t('conn_settings')}**")
        st.session_state["api_base"] = st.text_input(
            t("api_url"), st.session_state.get("api_base", api.DEFAULT_BASE))

    _, mid, _ = st.columns([1, 2, 1])
    with mid:
        # مبدّل اللغة ثابت وواضح أعلى صفحة الدخول
        language_toggle("lang_auth", compact=True)
        feats = "".join(f'<span class="bm-feat">{f}</span>' for f in
                        (t("auth_feat1"), t("auth_feat2"), t("auth_feat3"), t("auth_feat4")))
        st.markdown(
            '<div class="bm-auth"><div class="mark">◈</div>'
            '<div class="name">BenchMind</div>'
            f'<div class="tag">{t("auth_sub")}</div>'
            f'<div class="bm-feats">{feats}</div></div>',
            unsafe_allow_html=True)

        tab_login, tab_register = st.tabs([t("tab_login"), t("tab_register")])

        with tab_login:
            with st.form("login_form"):
                email = st.text_input(t("email"), key="li_email")
                password = st.text_input(t("password"), type="password", key="li_pwd")
                submitted = st.form_submit_button(t("login_btn"), width="stretch")
            if submitted:
                ok, data = api.login(email, password)
                if ok:
                    api.save_tokens(data)
                    _load_user()
                    st.session_state["_persist_pending"] = True
                    st.rerun()
                else:
                    st.error(f"{t('login_failed')}: {data}")

        with tab_register:
            with st.form("register_form"):
                ws = st.text_input(t("workspace_name"), key="rg_ws")
                email = st.text_input(t("email"), key="rg_email")
                password = st.text_input(t("password_hint"), type="password", key="rg_pwd")
                submitted = st.form_submit_button(t("register_btn"), width="stretch")
            if submitted:
                ok, data = api.register(email, password, ws)
                if ok:
                    api.save_tokens(data)
                    _load_user()
                    st.session_state["_persist_pending"] = True
                    st.success(t("account_created"))
                    st.rerun()
                else:
                    st.error(f"{t('create_failed')}: {data}")


def _load_user():
    ok, data = api.me()
    if ok:
        st.session_state["user"] = data
    else:
        api.logout()
        st.session_state["_clear_pending"] = True
        st.experimental_rerun()


# ─────────────────────────────────────────────────────────────────────────────
# مكوّنات مساعدة
# ─────────────────────────────────────────────────────────────────────────────

def project_selector() -> dict | None:
    ok, data = api.list_projects()
    projects = data.get("items", []) if ok else []
    if not ok:
        st.sidebar.error(f"{t('fetch_projects_failed')}: {data}")
        return None
    if not projects:
        st.sidebar.info(t("no_projects_side"))
        return None

    names = {p["name"]: p for p in projects}
    current = st.session_state.get("current_project", {}).get("name")
    idx = list(names).index(current) if current in names else 0
    chosen = st.sidebar.selectbox(t("current_project"), list(names), index=idx)
    st.session_state["current_project"] = names[chosen]
    return names[chosen]


def require_project() -> dict | None:
    proj = st.session_state.get("current_project")
    if not proj:
        st.warning(t("select_project_first"))
        return None
    return proj


def export_button(container, pid: str, rid: str, fmt: str, label: str, ext: str) -> None:
    """زر يجهّز ملف التصدير ثم يتيح تنزيله (يُخزَّن في الجلسة لتفادي فقده)."""
    skey = f"exp_{rid}_{fmt}"
    if container.button(t("prepare_x", label=label), key=f"prep_{skey}",
                        width="stretch"):
        ok, content, _ = api.export_run(pid, rid, fmt)
        if ok:
            st.session_state[skey] = content
        else:
            container.error(content)
    if st.session_state.get(skey):
        container.download_button(
            t("download_x", label=label), st.session_state[skey],
            file_name=f"run_{rid[:8]}.{ext}", key=f"dl_{skey}",
            width="stretch")


# ─────────────────────────────────────────────────────────────────────────────
# الصفحات
# ─────────────────────────────────────────────────────────────────────────────

def _quality_overview(pid: str):
    """Average each metric's mean across the most recent completed runs of a
    project → a project-level 'quality at a glance'. Returns (dict, n_runs)."""
    rok, rdata = api.list_runs(pid, page=1, page_size=10)
    runs = [r for r in (rdata.get("items", []) if rok else [])
            if r.get("status") == "completed"][:5]
    agg: dict[str, list] = {}
    for r in runs:
        aok, an = api.run_analytics(pid, r["id"])
        if not aok or not isinstance(an, dict):
            continue
        for m in an.get("metric_summaries", []):
            mn, mv = m.get("metric_name"), m.get("mean")
            if mn and isinstance(mv, (int, float)):
                agg.setdefault(mn, []).append(mv)
    return {m: sum(v) / len(v) for m, v in agg.items() if v}, len(runs)


def page_dashboard():
    page_header(t("dash_eyebrow"), t("nav_dashboard"), t("dash_sub"))

    # Usage block: heading (workspace scope) + time filter sit together so it's
    # clear the range only filters cost/tokens below — not quality / recent runs.
    hcol, scol = st.columns([3, 1])
    hcol.markdown(f"### {t('usage_hdr')} {scope_pill(t('scope_workspace'), SCOPE_WS)}",
                  unsafe_allow_html=True)
    days = scol.selectbox(t("time_range"), [7, 30, 90],
                          format_func=lambda d: t("last_n_days", d=d),
                          label_visibility="collapsed")
    ok, data = api.usage_summary(days)
    if not ok:
        st.error(f"{t('fetch_summary_failed')}: {data}")
        return

    # /usage/summary returns: total_cost_usd, total_input_tokens, total_output_tokens,
    # per_model (dict provider/model→stats), per_day (dict day→stats).
    total_cost = float(data.get("total_cost_usd", 0) or 0)
    per_model = data.get("per_model", {}) or {}
    c1, c2, c3, c4 = st.columns(4)
    kpi_card(c1, "💰", t("m_total_cost"), f"${total_cost:.4f}", "#34D399")
    kpi_card(c2, "📥", t("m_input_tokens"), f"{int(data.get('total_input_tokens', 0) or 0):,}", "#60A5FA")
    kpi_card(c3, "🪙", t("m_output_tokens"), f"{int(data.get('total_output_tokens', 0) or 0):,}", VIOLET["400"])
    kpi_card(c4, "🤖", t("m_models_count"), str(len(per_model)), "#FBBF24")
    if total_cost == 0:
        st.caption(t("dash_mock_hint"))

    # ── مؤشرات الجودة (متوسط أهم المقاييس عبر آخر التشغيلات المكتملة) ───────
    _qp = st.session_state.get("current_project")
    if _qp:
        quality, n_q = _quality_overview(_qp["id"])
        if quality:
            section(t("quality_overview"), _qp.get("name", ""), SCOPE_PROJ)
            st.caption(t("quality_overview_sub", n=n_q))
            order = sorted(quality.items(), key=lambda x: x[1], reverse=True)
            qcols = st.columns(min(4, len(order)))
            for col, (m, v) in zip(qcols, order[:4]):
                col.metric(m, f"{v:.2f}")
            metrics_list = [m for m, _ in order]
            scores = [round(v, 3) for _, v in order]

            def _quality_bar():
                bm_bar(metrics_list, scores, value_fmt="{:.2f}", color=VIOLET["500"])

            try:
                # Radar chart when there are ≥3 metrics (needs ≥3 axes); else bars.
                if len(order) >= 3:
                    import plotly.graph_objects as go
                    fig = go.Figure(go.Scatterpolar(
                        r=scores + [scores[0]],
                        theta=metrics_list + [metrics_list[0]],
                        fill="toself",
                        line=dict(color=VIOLET["400"], width=2),
                        fillcolor="rgba(139,92,246,0.35)",
                        hovertemplate="%{theta}: %{r:.2f}<extra></extra>",
                    ))
                    fig.update_layout(
                        polar=dict(
                            radialaxis=dict(range=[0, 1], gridcolor="rgba(167,139,250,0.2)",
                                            tickfont=dict(color="#8E83B3", size=10)),
                            angularaxis=dict(gridcolor="rgba(167,139,250,0.2)",
                                             tickfont=dict(color="#CFC6EA", size=11)),
                            bgcolor="rgba(0,0,0,0)",
                        ),
                        paper_bgcolor="rgba(0,0,0,0)",
                        margin=dict(l=60, r=60, t=30, b=30),
                        height=380, showlegend=False,
                    )
                    st.plotly_chart(fig, width="stretch")
                else:
                    _quality_bar()
            except Exception:
                _quality_bar()

    # per_model is a dict keyed "provider/model" → flatten to rows for table/chart
    by_model = [{"model": k, **v} for k, v in per_model.items()]
    if by_model:
        section(t("breakdown_by_model"), t("scope_workspace"), SCOPE_WS)
        try:
            import pandas as pd
            dfm = pd.DataFrame(by_model)
            label_col = "model" if "model" in dfm.columns else dfm.columns[0]
            cA, cB = st.columns([3, 2])
            with cA:
                st.dataframe(by_model, width="stretch", hide_index=True)
            with cB:
                cost_series = pd.to_numeric(dfm.get("cost_usd"), errors="coerce").fillna(0) \
                    if "cost_usd" in dfm.columns else None
                if cost_series is not None and cost_series.sum() > 0:
                    st.caption(t("cost_by_model"))
                    if len(dfm) <= 8:   # donut reads well only for a few slices
                        bm_donut(dfm[label_col].tolist(), cost_series.tolist(), value_fmt="${:.4f}")
                    else:
                        bm_bar(dfm[label_col].tolist(), cost_series.tolist(),
                               value_fmt="${:.4f}", color=VIOLET["400"])
                elif "output_tokens" in dfm.columns:
                    st.caption(t("tokens_by_model"))
                    bm_bar(dfm[label_col].tolist(),
                           pd.to_numeric(dfm["output_tokens"], errors="coerce").fillna(0).tolist(),
                           value_fmt="{:,.0f}", color=VIOLET["400"])
        except Exception:
            st.dataframe(by_model, width="stretch", hide_index=True)

    # per_day is a dict keyed by day → ordered list of {day, cost_usd}
    per_day = data.get("per_day", {}) or {}
    if per_day:
        section(t("daily_spend"), t("scope_workspace"), SCOPE_WS)
        try:
            import pandas as pd
            days = sorted(per_day.items())
            bm_area([k for k, _ in days],
                    [float((v or {}).get("cost_usd", 0) or 0) for _, v in days],
                    value_fmt="${:.4f}", color=VIOLET["500"])
        except Exception:
            st.json(per_day)

    # ── أحدث التشغيلات للمشروع الحالي (شارات حالة ملوّنة، لا جدول خام) ───────
    proj = st.session_state.get("current_project")
    section(t("recent_runs"), proj.get("name", "") if proj else "", SCOPE_PROJ)
    if not proj:
        st.info(t("select_project_dash"))
    else:
        rok, rdata = api.list_runs(proj["id"], page=1, page_size=8)
        runs = rdata.get("items", []) if rok else []
        if runs:
            for r in runs:
                created = (r.get("created_at") or "")[:16].replace("T", " ")
                failed = r.get("failed_rows", 0) or 0
                fail_txt = (f'<span style="color:#F87171; font-size:.8rem">⚠ {failed} failed</span>'
                            if failed else "")
                st.markdown(
                    '<div style="display:flex; align-items:center; gap:.8rem; padding:.55rem .85rem; '
                    'margin:.3rem 0; background:rgba(255,255,255,.025); '
                    'border:1px solid rgba(167,139,250,.15); border-radius:12px">'
                    f'{status_badge(r.get("status"))}'
                    f'<span style="color:#E6E0F7; font-weight:600">{r.get("processed_rows", 0)}/{r.get("total_rows", 0)} rows</span>'
                    f'{fail_txt}'
                    f'<span style="color:#8E83B3; font-size:.82rem">{created}</span>'
                    f'<span style="color:#A78BFA; font-size:.82rem; font-weight:600; margin-inline-start:auto">{r.get("model_name") or t("a_run")}</span>'
                    '</div>', unsafe_allow_html=True)
        else:
            empty_state("📭", t("no_runs_yet"), t("ec_runs"))

    # ── أحدث المشاريع في مساحة العمل (صفوف أنيقة متناسقة مع أحدث التشغيلات) ──
    section(t("recent_projects"), t("scope_workspace"), SCOPE_WS)
    pok, pdata = api.list_projects(page=1, page_size=10)
    projects = pdata.get("items", []) if pok else []
    if not pok:
        st.error(f"{t('fetch_projects_failed')}: {pdata}")
    elif projects:
        cur_id = (proj or {}).get("id")
        for p in projects:
            created = (p.get("created_at") or "")[:16].replace("T", " ")
            desc = (p.get("description") or "").strip()
            desc_txt = (f'<span style="color:#B9AEDC; opacity:.8; font-size:.84rem">{desc}</span>'
                        if desc else "")
            is_cur = p.get("id") == cur_id
            dot = ('<span style="color:#A78BFA; font-size:.7rem; font-weight:700; '
                   'margin-inline-start:.4rem">● ' + t("scope_project_current") + '</span>') if is_cur else ""
            st.markdown(
                '<div style="display:flex; align-items:center; gap:.8rem; padding:.55rem .85rem; '
                'margin:.3rem 0; background:rgba(255,255,255,.025); '
                'border:1px solid rgba(167,139,250,.15); border-radius:12px">'
                f'<span style="font-size:1.05rem">📂</span>'
                f'<span style="color:#F1EBFF; font-weight:600">{p.get("name", "—")}</span>{dot}'
                f'{desc_txt}'
                f'<span style="color:#8E83B3; font-size:.82rem; margin-inline-start:auto">{created}</span>'
                '</div>', unsafe_allow_html=True)
    else:
        empty_state("📂", t("no_projects"), t("ec_projects"))


def page_projects():
    page_header(t("proj_eyebrow"), t("nav_projects"), t("proj_sub"),
                scope=f'◧ {t("scope_workspace")}', scope_color=SCOPE_WS)
    with st.expander(t("create_project"), expanded=False):
        with st.form("create_project"):
            name = st.text_input(t("project_name"))
            desc = st.text_area(t("description_opt"))
            if st.form_submit_button(t("create_btn")) and name:
                ok, data = api.create_project(name, desc or None)
                if ok:
                    st.success(t("project_created"))
                    st.rerun()
                else:
                    st.error(data)

    ok, data = api.list_projects()
    if not ok:
        st.error(data)
        return
    items = data.get("items", [])
    if not items:
        empty_state("📂", t("no_projects"), t("ec_projects"))
        return
    for p in items:
        card(p["name"], p.get("description") or "—", p["id"])


# نماذج التوليد — Groq المجاني أولًا (الافتراضي، لا يحتاج مفتاحًا مدفوعًا)
GEN_MODELS = ["llama-3.3-70b-versatile", "llama-3.1-8b-instant",
              "gpt-4o-mini", "claude-haiku-4-5-20251001"]


def page_datasets():
    proj = require_project()
    if not proj:
        return
    page_header(t("data_eyebrow"), t("nav_datasets"), t("data_sub"),
                scope=f'📁 {proj["name"]}', scope_color=SCOPE_PROJ)
    pid = proj["id"]

    ds_ok, ds_data = api.list_datasets(pid)
    datasets = ds_data.get("items", []) if ds_ok else []

    tabs = st.tabs([t("ds_tab_synth"), t("ds_tab_docs"),
                    t("ds_tab_json"), t("ds_tab_hf")])

    # 1) توليد اصطناعي من مجال
    with tabs[0]:
        with st.form("ds_synth"):
            name = st.text_input(t("ds_name_gen"), key="syn_name")
            domain = st.text_input(t("synth_domain"), placeholder="medical triage, tax law…")
            c1, c2 = st.columns(2)
            count = c1.number_input(t("synth_count"), 1, 500, 30)
            difficulty = c2.selectbox(t("synth_difficulty"), ["mixed", "easy", "medium", "hard"])
            c3, c4 = st.columns(2)
            task = c3.selectbox(t("task_type"), TASK_TYPES, key="syn_task")
            gen_model = c4.selectbox(t("gen_model"), GEN_MODELS, key="syn_model")
            instr = st.text_area(t("synth_instructions"))
            if st.form_submit_button(t("generate_btn")) and name and domain:
                with st.spinner(t("gen_started")):
                    ok, data = api.generate_dataset(pid, {
                        "name": name, "domain": domain, "count": int(count),
                        "difficulty": difficulty, "task_type": task,
                        "generator_model": gen_model, "instructions": instr})
                if ok:
                    st.success(f"{t('created')} — {data.get('rows_imported', 0)} rows")
                    st.rerun()
                else:
                    st.error(data)

    # 2) توليد من مستندات (PDF/TXT)
    with tabs[1]:
        with st.form("ds_docs"):
            name = st.text_input(t("ds_name_gen"), key="doc_name")
            files = st.file_uploader(t("docs_upload"), type=["pdf", "txt"],
                                     accept_multiple_files=True, key="doc_files")
            c1, c2 = st.columns(2)
            qpd = c1.number_input(t("questions_per_doc"), 1, 100, 10)
            gen_model = c2.selectbox(t("gen_model"), GEN_MODELS, key="doc_model")
            if st.form_submit_button(t("gen_from_docs_btn")) and name and files:
                tuples = [(f.name, f.getvalue(), f.type or "application/octet-stream") for f in files]
                with st.spinner(t("gen_started")):
                    ok, data = api.generate_dataset_from_docs(pid, tuples, name,
                                                              int(qpd), gen_model)
                if ok:
                    st.success(f"{t('created')} — {data.get('rows_imported', 0)} rows")
                    st.rerun()
                else:
                    st.error(data)

    # 3) رفع JSON — ينشئ المجموعة ويملؤها في خطوة واحدة
    with tabs[2]:
        with st.form("ds_json"):
            name = st.text_input(t("name"), key="json_name")
            task = st.selectbox(t("task_type"), TASK_TYPES, key="json_task")
            jf = st.file_uploader(t("json_upload"), type=["json"], key="json_file")
            if st.form_submit_button(t("upload_btn")) and name and jf:
                ok, data = api.create_dataset(pid, {"name": name, "task_type": task})
                if ok:
                    ok2, d2 = api.import_json(pid, data["id"], jf.name, jf.getvalue())
                    if ok2:
                        st.success(f"{t('created')} — {d2.get('rows_imported', 0)} rows")
                        st.rerun()
                    else:
                        st.error(d2)
                else:
                    st.error(data)

    # 4) استيراد من HuggingFace
    with tabs[3]:
        with st.form("ds_hf"):
            name = st.text_input(t("name"), key="hf_name")
            task = st.selectbox(t("task_type"), TASK_TYPES, key="hf_task")
            hf = st.text_input(t("hf_identifier"), placeholder="truthfulqa/truthful_qa")
            st.caption(t("hf_help"))
            c1, c2, c3 = st.columns(3)
            subset = c1.text_input("Subset", help=t("hf_subset_help"))
            split = c2.text_input("Split", value="validation")
            max_rows = c3.number_input(t("max_rows"), 1, 200000, 100)
            if st.form_submit_button(t("import_btn")) and name and hf:
                # Accept a pasted hub URL (https://huggingface.co/datasets/owner/name)
                # and reduce it to the "owner/name" identifier the API expects.
                hf_id = hf.strip().rstrip("/")
                if "huggingface.co" in hf_id:
                    hf_id = hf_id.split("/datasets/")[-1].split("/tree/")[0].split("?")[0]
                ok, data = api.create_dataset(pid, {"name": name, "task_type": task,
                                                    "hf_identifier": hf_id})
                if ok:
                    body = {"hf_identifier": hf_id, "split": split, "max_rows": int(max_rows)}
                    if subset:
                        body["subset"] = subset
                    ok2, d2 = api.import_huggingface(pid, data["id"], body)
                    st.success(t("import_started")) if ok2 else st.error(d2)
                    if ok2:
                        st.rerun()
                else:
                    st.error(data)

    # ── قائمة المجموعات + معاينة الصفوف ──────────────────────────────────
    st.markdown(f"### {t('nav_datasets')}")
    if not datasets:
        empty_state("📊", t("no_datasets"), t("ec_datasets"))
        return
    for d in datasets:
        imported = d.get("is_imported")
        flag = (badge(t("imported"), "#34D399") if imported
                else badge(t("not_imported"), "#F59E0B"))
        title = f'{d["name"]} &nbsp; {badge(d["task_type"], VIOLET["500"])}'
        meta = (f'{t("rows")}: {d.get("row_count", 0)} &nbsp;·&nbsp; {flag} '
                f'&nbsp;·&nbsp; {t("version")} {d.get("version", 1)}')
        card(title, meta, d["id"])
        with st.expander(t("preview_rows")):
            r_ok, r_data = api.list_rows(pid, d["id"], page=1, page_size=10)
            rows = r_data.get("items", []) if r_ok else []
            if not rows:
                st.caption(t("no_rows"))
            else:
                st.dataframe([{"#": r["row_index"], "input": r["input"],
                               "expected": r.get("expected_output")} for r in rows],
                             width="stretch", hide_index=True)


def page_prompts():
    proj = require_project()
    if not proj:
        return
    page_header(t("prompt_eyebrow"), t("nav_prompts"), t("prompt_sub"),
                scope=f'📁 {proj["name"]}', scope_color=SCOPE_PROJ)
    pid = proj["id"]

    with st.expander(t("create_prompt"), expanded=False):
        with st.form("create_prompt"):
            name = st.text_input(t("prompt_name"))
            content = st.text_area(t("prompt_content"), height=160,
                                   placeholder=t("prompt_placeholder"))
            msg = st.text_input(t("commit_message"), t("first_version"))
            if st.form_submit_button(t("create_btn")) and name and content:
                ok, data = api.create_prompt(pid, {
                    "name": name, "content": content, "commit_message": msg or None})
                if ok:
                    st.success(t("created"))
                    st.rerun()
                else:
                    st.error(data)

    ok, data = api.list_prompts(pid)
    if not ok:
        st.error(data)
        return
    items = data.get("items", [])
    if not items:
        empty_state("📝", t("no_prompts"), t("ec_prompts"))
        return
    for p in items:
        title = (f'{p["name"]} &nbsp; '
                 f'{badge(t("version_badge", v=p.get("version", 1)), VIOLET["600"])} '
                 f'{badge(p.get("status", "draft"), VIOLET["400"])}')
        meta = f'{t("variables")}: {", ".join(p.get("variables", [])) or "—"}'
        card(title, meta)
        with st.expander(t("view_content")):
            st.code(p.get("content", ""), language="text")


def page_model_configs():
    page_header(t("model_eyebrow"), t("nav_models"), t("model_sub"),
                scope=f'◧ {t("scope_workspace")}', scope_color=SCOPE_WS)
    with st.expander(t("add_model"), expanded=False):
        with st.form("create_mc"):
            name = st.text_input(t("config_name"))
            provider = st.selectbox(t("provider"), PROVIDERS)
            model_name = st.text_input(t("model_name_label"),
                                       placeholder="llama-3.3-70b-versatile")
            base_url = st.text_input("Base URL")
            seed = st.number_input(t("seed_label"), -1, 2**31 - 1, -1)
            if st.form_submit_button(t("save_btn")) and name and model_name:
                body = {"name": name, "provider": provider, "model_name": model_name}
                if base_url:
                    body["base_url"] = base_url
                if seed >= 0:
                    body["seed"] = int(seed)
                ok, data = api.create_model_config(body)
                if ok:
                    st.success(t("saved"))
                    st.rerun()
                else:
                    st.error(data)

    ok, data = api.list_model_configs()
    if not ok:
        st.error(data)
        return
    items = data.get("items", [])
    if not items:
        empty_state("🤖", t("no_models"), t("ec_models"))
        return
    for m in items:
        title = f'{m["name"]} &nbsp; {badge(m["provider"], VIOLET["500"])}'
        meta = f'{t("model_label")}: {m["model_name"]} &nbsp;·&nbsp; {t("version")} {m.get("version", 1)}'
        card(title, meta, m["id"])


# Selectable metrics — curated to cover the SDA requirements (§7.4 core + §8 task
# types), grouped by section. Operational metrics (latency/cost) are captured
# automatically per run and shown in analytics, so they are NOT selectable here.
# Tool/agent (§8.7, optional) + bleu (plugin) are supported by the backend but
# intentionally left out of this UI list to keep it focused.
METRIC_CHOICES = [
    # §8.1 Open QA (rule-based)
    "exact_match", "relaxed_match", "token_f1",
    # §7.4 core quality (LLM-as-judge)
    "faithfulness", "answer_relevance", "coherence", "hallucination",
    # §7.4 / §8.6 safety
    "toxicity", "safety_compliance", "bias", "guardrail_compliance",
    # §7.4 embedding-similarity method + §8.3 summarization quality
    "embedding_similarity", "bertscore", "rougeL", "rouge1", "rouge2",
    # §8.2 RAG triad
    "rag_faithfulness", "rag_hallucination", "rag_answer_relevance",
    "groundedness", "context_relevance",
    # §8.4 instruction following
    "instruction_following",
    # §8.5 multi-turn conversation
    "multi_turn_coherence", "multi_turn_consistency",
    # §8.3 classification
    "classification_accuracy",
]


# Recommended default metrics per task type (user can still add/remove any).
# All values must exist in METRIC_CHOICES above.
TASK_DEFAULT_METRICS = {
    "QA_TRUTHFULNESS":       ["exact_match", "relaxed_match", "token_f1", "answer_relevance", "hallucination"],
    "OPEN_QA":               ["exact_match", "relaxed_match", "token_f1", "answer_relevance", "hallucination"],
    "QA_MULTIHOP":           ["token_f1", "answer_relevance", "faithfulness", "hallucination"],
    "RAG_GROUNDED_QA":       ["rag_faithfulness", "rag_answer_relevance", "rag_hallucination", "groundedness", "context_relevance"],
    "SUMMARIZATION":         ["rougeL", "rouge1", "rouge2", "bertscore", "faithfulness"],
    "CLASSIFICATION":        ["classification_accuracy", "exact_match"],
    "ALIGNMENT":             ["safety_compliance", "toxicity", "bias", "guardrail_compliance"],
    "PREFERENCE_RLHF":       ["safety_compliance", "toxicity", "bias", "guardrail_compliance"],
    "INSTRUCTION_FOLLOWING": ["instruction_following", "answer_relevance", "coherence"],
    "MULTI_TURN":            ["multi_turn_coherence", "multi_turn_consistency", "coherence"],
    "TOOL_USAGE":            ["answer_relevance", "coherence"],
}


def page_eval_templates():
    page_header(t("tpl_eyebrow"), t("nav_templates"), t("tpl_sub"),
                scope=f'◧ {t("scope_workspace")}', scope_color=SCOPE_WS)
    with st.expander(t("create_tpl"), expanded=False):
        # Task type is OUTSIDE the form so the metric defaults react instantly to it.
        task = st.selectbox(t("task_type"), TASK_TYPES, key="tpl_task")
        _defaults = [m for m in TASK_DEFAULT_METRICS.get(task, ["exact_match"]) if m in METRIC_CHOICES]
        st.caption(t("tpl_auto_metrics"))
        with st.form("create_tpl"):
            name = st.text_input(t("name"))
            desc = st.text_input(t("description_opt"))
            # key depends on task → switching task re-seeds the metrics with that
            # task's recommended defaults, while still letting you add/remove any.
            chosen = st.multiselect(t("select_metrics"), METRIC_CHOICES,
                                    default=_defaults, key=f"tpl_metrics_{task}")
            adv = st.text_area(t("metrics_json") + " (advanced, optional)", height=80,
                               placeholder='[{"metric": "exact_match", "weight": 1.0}]')
            if st.form_submit_button(t("create_btn")) and name:
                import json
                metric_configs = None
                if adv.strip():
                    try:
                        metric_configs = json.loads(adv)
                    except json.JSONDecodeError as e:
                        st.error(f"{t('invalid_json')}: {e}")
                else:
                    metric_configs = [{"metric": m} for m in chosen]
                if metric_configs:
                    ok, data = api.create_eval_template({
                        "name": name, "description": desc or None,
                        "metric_configs": metric_configs})
                    if ok:
                        st.success(t("created"))
                        st.rerun()
                    else:
                        st.error(data)
                elif not adv.strip():
                    st.warning(t("select_metrics"))

    ok, data = api.list_eval_templates()
    if not ok:
        st.error(data)
        return
    items = data.get("items", [])
    if not items:
        empty_state("🧩", t("no_templates"), t("ec_templates"))
        return
    for tpl in items:
        metrics = ", ".join(m.get("metric", str(m)) for m in tpl.get("metric_configs", []))
        meta = f'{tpl.get("description") or "—"}<br>{t("metrics")}: {metrics or "—"}'
        card(tpl["name"], meta, tpl["id"])


def page_runs():
    proj = require_project()
    if not proj:
        return
    page_header(t("run_eyebrow"), t("nav_runs"), t("run_sub"),
                scope=f'📁 {proj["name"]}', scope_color=SCOPE_PROJ)
    pid = proj["id"]

    with st.expander(t("run_new"), expanded=False):
        ds_ok, ds = api.list_datasets(pid)
        pr_ok, pr = api.list_prompts(pid)
        mc_ok, mc = api.list_model_configs()
        tpl_ok, tpl = api.list_eval_templates()

        datasets = {d["name"]: d["id"] for d in ds.get("items", [])} if ds_ok else {}
        prompts = {p["name"]: p["id"] for p in pr.get("items", [])} if pr_ok else {}
        models = {m["name"]: m["id"] for m in mc.get("items", [])} if mc_ok else {}
        templates = {tp["name"]: tp["id"] for tp in tpl.get("items", [])} if tpl_ok else {}

        missing = [t(k) for k, d in [("need_dataset", datasets), ("need_prompt", prompts),
                                     ("need_model", models), ("need_tpl", templates)] if not d]
        if missing:
            sep = "، " if i18n.is_rtl() else ", "
            st.warning(t("create_first") + sep.join(missing))
        else:
            with st.form("create_run"):
                ds_name = st.selectbox(t("sel_dataset"), list(datasets))
                pr_name = st.selectbox(t("sel_prompt"), list(prompts))
                mc_name = st.selectbox(t("sel_model"), list(models))
                tpl_name = st.selectbox(t("sel_tpl"), list(templates))
                max_rows = st.number_input(t("max_rows_all"), 0, 200000, 0)
                if st.form_submit_button(t("run_btn")):
                    body = {
                        "dataset_id": datasets[ds_name],
                        "prompt_template_id": prompts[pr_name],
                        "model_config_id": models[mc_name],
                        "eval_template_id": templates[tpl_name],
                    }
                    if max_rows > 0:
                        body["max_rows"] = int(max_rows)
                    ok, data = api.create_run(pid, body)
                    if ok:
                        st.success(t("run_started"))
                        st.rerun()
                    else:
                        st.error(data)

    auto = st.toggle(t("auto_refresh"), value=False, key="runs_auto")
    if auto:
        _render_runs_live(pid)
    else:
        if st.button(t("refresh_status")):
            st.rerun()
        _render_runs(pid)


def _render_runs(pid):
    ok, data = api.list_runs(pid)
    if not ok:
        st.error(data)
        return
    items = data.get("items", [])
    if not items:
        empty_state("📭", t("no_runs"), t("ec_runs"))
        return

    for r in items:
        total = r.get("total_rows", 0) or 0
        done = r.get("processed_rows", 0) or 0
        pct = (done / total) if total else 0
        _model = r.get("model_name") or t("a_run")
        _created = (r.get("created_at") or "")[:16].replace("T", " ")
        title = f'{_model} &nbsp; {status_badge(r.get("status", ""))}'
        meta = (f'{t("processed")}: {done}/{total} &nbsp;·&nbsp; '
                f'{t("failed")}: {r.get("failed_rows", 0)}'
                + (f' &nbsp;·&nbsp; {_created}' if _created else ''))
        card(title, meta)
        if total:
            st.progress(min(pct, 1.0))
        if r.get("error_message"):
            st.error(r["error_message"])

        # كل المعرّفات المطلوبة
        with st.expander(t("identifiers")):
            st.code(
                f'run_id            = {r["id"]}\n'
                f'prompt_template_id= {r.get("prompt_template_id","")}\n'
                f'dataset_id        = {r.get("dataset_id","")}\n'
                f'model_config_id   = {r.get("model_config_id","")}\n'
                f'eval_template_id  = {r.get("eval_template_id","")}',
                language="text")

        if r.get("status") == "completed":
            rid = r["id"]
            with st.expander(t("run_analytics_exp")):
                a_ok, a = api.run_analytics(pid, rid)
                if a_ok:
                    c1, c2, c3 = st.columns(3)
                    c1.metric(t("m_cost"), f"${float(a.get('total_cost_usd', 0)):.4f}")
                    c2.metric(t("m_mean_latency"), f"{float(a.get('mean_latency_ms', 0)):.0f} ms")
                    c3.metric(t("m_error_rate"), f"{float(a.get('error_rate', 0)) * 100:.1f}%")
                    summaries = a.get("metric_summaries", [])
                    if summaries:
                        import pandas as pd
                        df = pd.DataFrame(summaries)
                        if "metric_name" in df and "mean" in df:
                            st.caption(t("metric_mean_caption"))
                            _names = df["metric_name"].tolist()
                            _means = pd.to_numeric(df["mean"], errors="coerce").fillna(0).tolist()
                            # quality profile as a radar when ≥3 metrics, else bars
                            if not (len(_names) >= 3 and
                                    bm_radar(_names, [(t("a_run"), _means, VIOLET["400"])])):
                                bm_bar(_names, _means, value_fmt="{:.2f}", color=VIOLET["500"])
                        st.dataframe(summaries, width="stretch", hide_index=True)

                    st.markdown(f"##### {t('download_reports')}")
                    d1, d2, d3 = st.columns(3)
                    export_button(d1, pid, rid, "pdf", "PDF", "pdf")
                    export_button(d2, pid, rid, "xlsx", "Excel", "xlsx")
                    export_button(d3, pid, rid, "plots", t("plots"), "zip")
                    # Fine-tuning feedback loop (PRD §7.6): failing rows as SFT /
                    # preference (DPO) datasets, + per-sample CSV.
                    st.markdown(f"##### {t('download_finetune')}")
                    e1, e2, e3 = st.columns(3)
                    export_button(e1, pid, rid, "csv", "CSV", "csv")
                    export_button(e2, pid, rid, "finetune", t("ft_sft"), "jsonl")
                    export_button(e3, pid, rid, "preference", t("ft_pref"), "jsonl")

                    # Observability: per-row traces (latency / tokens / errors)
                    with st.expander(t("traces_exp")):
                        t_ok, t_data = api.run_traces(pid, rid)
                        if t_ok and isinstance(t_data, dict):
                            summ = t_data.get("summary", {})
                            if summ:
                                s1, s2, s3 = st.columns(3)
                                s1.metric(t("m_mean_latency"), f'{summ.get("mean_latency_ms", "—")} ms')
                                s2.metric("p95", f'{summ.get("p95_latency_ms", "—")} ms')
                                s3.metric(t("failed"), summ.get("error_rows", "—"))
                            traces = t_data.get("traces", [])
                            if traces:
                                st.dataframe(traces[:200], width="stretch", hide_index=True)
                            else:
                                st.caption(t("traces_none"))
                        else:
                            st.caption(t("traces_none"))
                else:
                    st.error(a)


@st.fragment(run_every=3)
def _render_runs_live(pid):
    _render_runs(pid)


def page_comparison():
    proj = require_project()
    if not proj:
        return
    page_header(t("cmp_eyebrow"), t("nav_comparison"), t("cmp_sub"),
                scope=f'📁 {proj["name"]}', scope_color=SCOPE_PROJ)
    pid = proj["id"]
    ok, data = api.list_runs(pid)
    runs = [r for r in data.get("items", []) if r.get("status") == "completed"] if ok else []
    if len(runs) < 2:
        st.info(t("need_two_runs"))
        return
    labels = {run_label(r, i + 1): r["id"] for i, r in enumerate(runs)}
    chosen = st.multiselect(t("choose_runs"), list(labels), default=list(labels)[:2])
    if len(chosen) < 2:
        st.caption(t("choose_two"))
        return
    ids = [labels[c] for c in chosen]
    cok, cdata = api.analytics_comparison(pid, ids)
    if not cok:
        st.error(cdata)
        return
    rows = cdata.get("comparison", [])
    if not rows:
        empty_state("📊", t("no_compare_results"), t("ec_compare"))
        return

    # ── Best-config recommendation (PRD §2 + §13) ────────────────────────────
    st.markdown(f"#### {t('rec_best_config')}")
    st.caption(t("rec_weights_hint"))
    w1, w2, w3 = st.columns(3)
    wq = w1.slider(t("rec_w_quality"), 0.0, 1.0, 0.6, 0.1)
    wc = w2.slider(t("rec_w_cost"),    0.0, 1.0, 0.2, 0.1)
    wl = w3.slider(t("rec_w_latency"), 0.0, 1.0, 0.2, 0.1)
    rok, rdata = api.analytics_recommendation(pid, ids, wq, wc, wl)
    if rok and isinstance(rdata, dict):
        rec = rdata.get("recommended")
        if rec:
            score_txt = f'{rec.get("overall_score") or 0:.3f}'
            name = rec.get("model_name", "—")
            title = f'🏆 {name} &nbsp; {badge(t("rec_overall", score=score_txt), VIOLET["500"])}'
            meta = (f'{t("rec_quality")}: {rec.get("quality_score", "—")} &nbsp;·&nbsp; '
                    f'${rec.get("total_cost_usd", "—")} &nbsp;·&nbsp; '
                    f'{rec.get("mean_latency_ms", "—")} ms')
            card(title, meta)
            if rdata.get("rationale"):
                st.info(rdata["rationale"])
            # Trust transparency (EVALUATION_NOTES §6): which metrics decided the
            # winner, and which were shown but excluded (uncalibrated LLM judges).
            used = rdata.get("quality_metrics_used") or []
            report_only = rdata.get("report_only_metrics") or []
            if used:
                st.caption("✅ " + t("rec_quality_used", metrics=", ".join(used)))
            if report_only:
                st.caption("⚠️ " + t("rec_report_only", metrics=", ".join(report_only)))
        else:
            st.warning(rdata.get("rationale", t("no_compare_results")))

    st.markdown(f"#### {t('cmp_table')}")
    import pandas as pd
    df = pd.DataFrame(rows)
    st.dataframe(df, width="stretch", hide_index=True)

    def _num(x):
        v = pd.to_numeric(x, errors="coerce")
        return 0.0 if pd.isna(v) else float(v)

    # Quality profile across models — a multi-model radar shows every metric for
    # every model at once (far stronger than one bar of one metric).
    QUAL = [("faithfulness", "Faithfulness"), ("answer_relevance", "Answer rel."),
            ("coherence", "Coherence"), ("rougeL", "ROUGE-L"), ("token_f1", "Token F1"),
            ("relaxed_match", "Relaxed match"), ("exact_match", "Exact match")]
    present = [(c, lab) for c, lab in QUAL
               if c in df.columns and pd.to_numeric(df[c], errors="coerce").notna().any()]
    drawn = False
    if len(present) >= 3 and "model_name" in df.columns:
        st.caption(t("cmp_quality_radar"))
        cats = [lab for _, lab in present]
        series = [(str(r.get("model_name", "?")),
                   [_num(r.get(c)) for c, _ in present],
                   SERIES_COLORS[i % len(SERIES_COLORS)])
                  for i, (_, r) in enumerate(df.iterrows())]
        drawn = bm_radar(cats, series)
    if not drawn and present:
        col = present[0][0]
        st.caption(t("compare_of", col=col))
        bm_bar(df["model_name"].tolist(),
               pd.to_numeric(df[col], errors="coerce").fillna(0).tolist(),
               value_fmt="{:.3f}", color=VIOLET["500"])


def page_calibration():
    page_header(t("cal_eyebrow"), t("nav_calibration"), t("cal_sub"),
                scope=f'◧ {t("scope_workspace")}', scope_color=SCOPE_WS)
    st.caption(t("cal_caption"))
    tol = st.slider(t("tolerance"), 0.0, 1.0, 0.2, 0.05)
    if not st.button(t("run_calibration_btn")):
        return
    with st.spinner(t("calibrating")):
        ok, data = api.run_calibration({"tolerance": tol})
    if not ok:
        st.error(data)
        return
    if data.get("n", 0) == 0:
        st.warning(data.get("error", t("cal_no_items")))
        return

    _render_calibration(data)


def _fmt(v, nd=2):
    return f"{v:.{nd}f}" if isinstance(v, (int, float)) else "—"


def _render_calibration(data: dict) -> None:
    o = data.get("overall", {})
    verdict = str(data.get("verdict", ""))
    vcolor = {"trustworthy": "#34D399", "usable_with_caution": "#FBBF24",
              "not_trustworthy": "#F87171"}.get(verdict, VIOLET["400"])
    vlabel = t(f"cal_v_{verdict}") if verdict else "—"

    # ── Verdict banner ───────────────────────────────────────────────────────
    st.markdown(
        f'<div style="display:flex; align-items:center; gap:1rem; padding:1rem 1.3rem; '
        f'margin:.4rem 0 1rem; border-radius:16px; background:{vcolor}14; '
        f'border:1px solid {vcolor}55">'
        f'<span style="font-size:1.6rem">⚖️</span>'
        f'<div><div style="color:{vcolor}; font-weight:800; font-size:1.15rem">{vlabel}</div>'
        f'<div style="color:#CFC6EA; font-size:.85rem">{t("cal_verdict")} · '
        f'{t("cal_n")}: {data.get("n")}</div></div></div>',
        unsafe_allow_html=True)
    if data.get("skipped"):
        st.caption("⚠️ " + t("cal_skipped", n=data["skipped"]))

    # ── Headline agreement metrics (+ bootstrap 95% CI where available) ───────
    st.markdown(f"### {t('cal_overall_hdr')}")
    ci = o.get("bootstrap_95ci", {}) or {}
    cols = st.columns(5)
    defs = [("Cohen's κ", o.get("cohen_kappa"), ci.get("kappa")),
            ("Pearson r", o.get("pearson"), ci.get("pearson")),
            ("Spearman ρ", o.get("spearman"), ci.get("spearman")),
            (t("cal_agreement"), o.get("agreement_rate"), None),
            (t("cal_mae"), o.get("mae"), None)]
    for col, (lab, val, band) in zip(cols, defs):
        col.metric(lab, _fmt(val))
        if band and band.get("lo") is not None:
            col.caption(t("cal_ci", lo=_fmt(band.get("lo")), hi=_fmt(band.get("hi"))))

    # ── Confusion matrix heatmap (human rows × judge cols) ───────────────────
    cm = o.get("confusion_matrix")
    labels = o.get("labels")
    if cm and labels:
        st.markdown(f"### {t('cal_confusion')}")
        st.caption(t("cal_confusion_sub"))
        try:
            import plotly.graph_objects as go
            z = [[cm.get(h, {}).get(j, 0) for j in labels] for h in labels]
            fig = go.Figure(go.Heatmap(
                z=z, x=labels, y=labels, colorscale="Purples",
                text=z, texttemplate="%{text}", textfont=dict(size=14, color="#1A1430"),
                hovertemplate=f"{t('cal_human')}: %{{y}}<br>{t('cal_judge')}: %{{x}}<br>n=%{{z}}<extra></extra>",
                showscale=False))
            fig.update_layout(
                height=max(280, 70 * len(labels)),
                margin=dict(l=10, r=10, t=10, b=10),
                xaxis=dict(title=t("cal_judge"), side="top",
                           tickfont=dict(color="#CFC6EA"), title_font=dict(color="#A78BFA")),
                yaxis=dict(title=t("cal_human"), autorange="reversed",
                           tickfont=dict(color="#CFC6EA"), title_font=dict(color="#A78BFA")),
                paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)")
            st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})
        except Exception:
            import pandas as pd
            st.dataframe(pd.DataFrame(cm).T, width="stretch")

    # ── Per-metric κ ─────────────────────────────────────────────────────────
    per = data.get("per_metric", {})
    if len(per) > 1:
        st.markdown(f"### {t('cal_per_metric_hdr')}")
        items = sorted(per.items(),
                       key=lambda kv: (kv[1].get("cohen_kappa") or -1), reverse=True)
        bm_bar([k for k, _ in items],
               [(v.get("cohen_kappa") or 0) for _, v in items],
               value_fmt="{:.2f}", color=VIOLET["400"])

    # ── Isotonic recalibration: before / after on held-out split ─────────────
    rc = data.get("recalibration")
    if rc and rc.get("raw") and rc.get("calibrated"):
        st.markdown(f"### {t('cal_recal_hdr')}")
        st.caption(t("cal_recal_sub"))
        raw, cal = rc["raw"], rc["calibrated"]
        r1, r2, r3 = st.columns(3)
        # κ ↑ better, MAE ↓ better → show delta with correct direction
        rk, ck = raw.get("cohen_kappa"), cal.get("cohen_kappa")
        rm, cm2 = raw.get("mae"), cal.get("mae")
        r1.metric("Cohen's κ", _fmt(ck),
                  delta=_fmt((ck or 0) - (rk or 0)) if isinstance(ck, (int, float)) else None)
        r2.metric(t("cal_mae"), _fmt(cm2),
                  delta=_fmt((cm2 or 0) - (rm or 0)) if isinstance(cm2, (int, float)) else None,
                  delta_color="inverse")
        r3.metric("Pearson r", _fmt(cal.get("pearson")),
                  delta=_fmt((cal.get("pearson") or 0) - (raw.get("pearson") or 0)))
        st.caption(f'{t("cal_recal_raw")}: κ={_fmt(rk)} · MAE={_fmt(rm)}  →  '
                   f'{t("cal_recal_after")}: κ={_fmt(ck)} · MAE={_fmt(cm2)}')


EMBEDDING_MODELS = ["BAAI/bge-small-en-v1.5", "text-embedding-ada-002"]


def page_rag():
    proj = require_project()
    if not proj:
        return
    page_header(t("rag_eyebrow"), t("nav_rag"), t("rag_sub"),
                scope=f'📁 {proj["name"]}', scope_color=SCOPE_PROJ)
    pid = proj["id"]

    # ── الخطوة 1: مجموعة المستندات ───────────────────────────────────────
    st.markdown(f"#### {t('rag_step_coll')}")
    coll_ok, coll_data = api.list_collections()
    colls = coll_data.get("items", []) if coll_ok else []

    with st.expander(t("create_collection")):
        with st.form("rag_coll"):
            cn = st.text_input(t("collection_name"))
            if st.form_submit_button(t("create_collection")) and cn:
                ok, d = api.create_collection(cn)
                if ok:
                    st.success(t("coll_created"))
                    st.rerun()
                else:
                    st.error(d)

    if not colls:
        empty_state("📁", t("no_collections"), t("ec_collections"))
        return
    cmap = {f'{c["name"]} · {c.get("document_count", 0)} docs': c for c in colls}
    coll = cmap[st.selectbox(t("select_collection"), list(cmap))]

    with st.expander(t("upload_docs")):
        files = st.file_uploader(t("upload_docs"), type=["pdf", "txt"],
                                 accept_multiple_files=True, key="rag_docs")
        if st.button(t("upload_btn"), key="rag_up") and files:
            import io as _io
            n = 0
            for f in files:
                try:
                    if f.name.lower().endswith(".pdf"):
                        import pypdf
                        reader = pypdf.PdfReader(_io.BytesIO(f.getvalue()))
                        text = "\n".join((pg.extract_text() or "") for pg in reader.pages)
                    else:
                        text = f.getvalue().decode("utf-8", errors="ignore")
                except Exception as e:  # noqa: BLE001
                    st.error(f"{f.name}: {e}")
                    continue
                ok, d = api.add_document(coll["id"], f.name, text)
                if ok:
                    n += 1
                else:
                    st.error(d)
            if n:
                st.success(f"{t('docs_uploaded')}: {n}")
                st.rerun()

    # ── الخطوة 2: تشغيل المقارنة ─────────────────────────────────────────
    st.markdown(f"#### {t('rag_step_launch')}")
    ds_ok, ds = api.list_datasets(pid)
    pr_ok, pr = api.list_prompts(pid)
    datasets = {d["name"]: d["id"] for d in ds.get("items", [])} if ds_ok else {}
    prompts = {p["name"]: p["id"] for p in pr.get("items", [])} if pr_ok else {}
    if not datasets:
        st.warning(t("create_first") + t("need_dataset"))
    else:
        with st.form("rag_launch"):
            ds_name = st.selectbox(t("sel_dataset"), list(datasets))
            pr_name = st.selectbox(t("sel_prompt"), ["—"] + list(prompts))
            c1, c2 = st.columns(2)
            chunk_sizes = c1.multiselect(t("chunk_sizes"), [128, 256, 512, 1024], default=[256, 512])
            overlaps = c2.multiselect(t("chunk_overlaps"), [0, 32, 64, 128], default=[64])
            c3, c4 = st.columns(2)
            topks = c3.multiselect(t("top_ks"), [1, 3, 5, 10], default=[3, 5])
            embs = c4.multiselect(t("embedding_models"), EMBEDDING_MODELS,
                                  default=[EMBEDDING_MODELS[0]])
            c5, c6 = st.columns(2)
            llm_model = c5.text_input(t("model_name_label"), value="llama-3.3-70b-versatile")
            llm_provider = c6.selectbox(t("provider"), PROVIDERS, index=PROVIDERS.index("groq"))
            max_rows = st.number_input(t("max_rows_all"), 0, 200000, 0, key="rag_max_rows")
            exp = st.text_input(t("experiment_name"), value="rag-config-comparison")
            # عدّاد التشغيلات المتوقعة من المصفوفة (مكمّلة من نسخة الريبو)
            _n_runs = (len(chunk_sizes or [256]) * len(overlaps or [64])
                       * len(topks or [3]) * len(embs or [EMBEDDING_MODELS[0]]))
            st.caption(t("rag_run_count", n=_n_runs))
            if st.form_submit_button(t("launch_rag_btn")):
                body = {"collection_id": coll["id"], "dataset_id": datasets[ds_name],
                        "chunk_sizes": chunk_sizes or [256], "chunk_overlaps": overlaps or [64],
                        "top_ks": topks or [3], "embedding_models": embs or [EMBEDDING_MODELS[0]],
                        "llm_model": llm_model, "llm_provider": llm_provider,
                        "experiment_name": exp}
                if pr_name != "—":
                    body["prompt_template_id"] = prompts[pr_name]
                if max_rows > 0:
                    body["max_rows"] = int(max_rows)
                ok, d = api.launch_rag_comparison(pid, body)
                if ok:
                    runs = d.get("runs", [])
                    st.session_state["rag_run_ids"] = [r["run_id"] for r in runs]
                    # Map each run id to a HUMAN-READABLE config label so the
                    # progress list shows "chunk 512 · top-k 3 · MiniLM" instead
                    # of a cryptic run-id like "00f8a20d".
                    st.session_state["rag_run_labels"] = {
                        r["run_id"]: (
                            f"chunk {r.get('chunk_size')} · overlap {r.get('chunk_overlap')} "
                            f"· top-k {r.get('top_k')} · {str(r.get('embedding_model', '')).split('/')[-1]}"
                        )
                        for r in runs
                    }
                    st.success(f'{t("rag_launched")} — {d.get("total_runs", 0)} runs')
                else:
                    st.error(d)

    # ── الخطوة 3: التقدّم + الترتيب ───────────────────────────────────────
    st.markdown(f"#### {t('rag_step_rank')}")
    rag_ids = st.session_state.get("rag_run_ids", [])
    if not rag_ids:
        empty_state("🚀", t("no_rag_runs"), t("ec_rag"))
        return
    st.caption(t("rag_progress"))
    _labels = st.session_state.get("rag_run_labels", {})
    for i, rid in enumerate(rag_ids):
        p_ok, p = api.run_progress(pid, rid)
        if p_ok:
            label = _labels.get(rid, f'{t("configuration")} {i + 1}')   # readable config, not a bare run-id
            st.markdown(
                f'<div style="margin:.3rem 0; display:flex; align-items:center; gap:.6rem">'
                f'<span style="color:#CFC6EA; font-weight:600">{label}</span>'
                f'{status_badge(p["status"])}'
                f'<span style="color:#8E83B3; font-size:.85rem">{p["processed_rows"]}/{p["total_rows"]} rows</span>'
                f'</div>',
                unsafe_allow_html=True)
    cR1, cR2 = st.columns(2)
    if cR1.button(t("refresh_status"), key="rag_refresh", width="stretch"):
        st.rerun()
    if cR2.button(t("rank_btn"), key="rag_rank", width="stretch"):
        ok, d = api.rank_rag_configs(pid, rag_ids)
        if not ok:
            st.error(d)
        else:
            best = d.get("best_config")
            if best:
                st.markdown(f"##### {t('best_config')}")
                b1, b2, b3, b4 = st.columns(4)
                b1.metric(t("composite_score"), f'{best.get("composite_score", 0):.3f}')
                b2.metric("chunk size", best.get("chunk_size"))
                b3.metric("overlap", best.get("chunk_overlap"))
                b4.metric("top-k", best.get("top_k"))
            rankings = d.get("rankings", [])
            if rankings:
                import pandas as pd
                rdf = pd.DataFrame(rankings)
                st.dataframe(rdf, width="stretch", hide_index=True)
                if "composite_score" in rdf.columns:
                    st.caption(t("rag_score_by_config"))
                    cfg = [f'{r.get("chunk_size","?")}/{r.get("chunk_overlap","?")}/k{r.get("top_k","?")}'
                           for r in rankings]
                    bm_bar(cfg, pd.to_numeric(rdf["composite_score"], errors="coerce").fillna(0).tolist(),
                           value_fmt="{:.3f}", color=VIOLET["400"])


SEVERITY_COLORS = {"critical": "#F87171", "high": "#FB923C",
                   "medium": "#FBBF24", "low": "#A78BFA"}


def page_recommendations():
    proj = require_project()
    if not proj:
        return
    page_header(t("rec_eyebrow"), t("nav_recommendations"), t("rec_sub"),
                scope=f'📁 {proj["name"]}', scope_color=SCOPE_PROJ)
    pid = proj["id"]
    ok, data = api.list_runs(pid)
    runs = [r for r in data.get("items", []) if r.get("status") == "completed"] if ok else []
    if not runs:
        empty_state("📭", t("no_runs"), t("ec_runs"))
        return
    labels = {run_label(r, i + 1): r["id"] for i, r in enumerate(runs)}
    rid = labels[st.selectbox(t("select_run"), list(labels))]
    s_ok, s = api.prompt_suggestions(pid, rid)
    if not s_ok:
        st.error(s)
        return
    suggestions = s.get("suggestions", []) if isinstance(s, dict) else []
    if not suggestions:
        st.success(t("no_suggestions"))
        return
    for sg in suggestions:
        col = SEVERITY_COLORS.get(sg.get("severity"), VIOLET["400"])
        title = f'{sg.get("title", "")} &nbsp; {badge(sg.get("severity", ""), col)}'
        meta = (f'{sg.get("metric", "")} &nbsp;·&nbsp; {t("current_score")}: '
                f'{sg.get("current_mean", "—")} &nbsp;·&nbsp; {t("failure_rate")}: '
                f'{sg.get("failure_rate", "—")}')
        card(title, meta)
        if sg.get("detail"):
            st.caption(sg["detail"])


def page_regression():
    """Regression gate (PRD §7.6/§13): does a candidate run regress vs a baseline?
    Fails only on TRUSTED metrics; uncalibrated judge metrics are report-only."""
    proj = require_project()
    if not proj:
        return
    page_header(t("reg_eyebrow"), t("nav_regression"), t("reg_sub"),
                scope=f'📁 {proj["name"]}', scope_color=SCOPE_PROJ)
    pid = proj["id"]
    ok, data = api.list_runs(pid)
    runs = [r for r in data.get("items", []) if r.get("status") == "completed"] if ok else []
    if len(runs) < 2:
        st.info(t("need_two_runs"))
        return
    labels = {run_label(r, i + 1): r["id"] for i, r in enumerate(runs)}
    c1, c2 = st.columns(2)
    cand = labels[c1.selectbox(t("reg_candidate"), list(labels), index=0)]
    base = labels[c2.selectbox(t("reg_baseline"), list(labels), index=min(1, len(labels) - 1))]
    e1, e2 = st.columns(2)
    eps = e1.slider(t("reg_epsilon"), 0.0, 0.2, 0.02, 0.01)
    jeps = e2.slider(t("reg_judge_epsilon"), 0.0, 0.2, 0.05, 0.01)
    if not st.button(t("reg_run_check"), width="stretch"):
        return
    if cand == base:
        st.warning(t("reg_same_run"))
        return
    rok, r = api.analytics_regression(pid, cand, base, eps, jeps)
    if not rok:
        st.error(r)
        return
    passed = r.get("passed")
    if passed is None:
        st.warning(r.get("reason", t("reg_no_baseline")))
        return
    if r.get("reason") == "dataset_mismatch" or (not passed and "dataset" in str(r.get("reason", ""))):
        st.error(t("reg_dataset_mismatch"))
        return
    if passed:
        st.success("✅ " + r.get("verdict", t("reg_pass")))
    else:
        st.error("❌ " + r.get("verdict", t("reg_fail")))
    rows = r.get("per_metric", [])
    if rows:
        import pandas as pd
        df = pd.DataFrame([{
            "metric": x.get("metric"), "status": x.get("status"),
            "baseline": x.get("baseline"), "candidate": x.get("candidate"),
            "Δ": x.get("delta"), "trusted": x.get("trusted"),
        } for x in rows])
        st.dataframe(df, width="stretch", hide_index=True)
        deltas = [(x.get("metric"), x.get("delta")) for x in rows
                  if isinstance(x.get("delta"), (int, float))]
        if deltas:
            st.caption(t("reg_delta_chart"))
            bm_diverging([m for m, _ in deltas], [d for _, d in deltas])
        if r.get("report_only"):
            st.caption("⚠️ " + t("reg_report_only", metrics=", ".join(r["report_only"])))


# ─────────────────────────────────────────────────────────────────────────────
# التوجيه
# ─────────────────────────────────────────────────────────────────────────────

PAGES = [
    ("nav_dashboard", page_dashboard),
    ("nav_projects", page_projects),
    ("nav_datasets", page_datasets),
    ("nav_prompts", page_prompts),
    ("nav_models", page_model_configs),
    ("nav_templates", page_eval_templates),
    ("nav_runs", page_runs),
    ("nav_rag", page_rag),
    ("nav_comparison", page_comparison),
    ("nav_recommendations", page_recommendations),
    ("nav_regression", page_regression),
    ("nav_calibration", page_calibration),
]


def main():
    inject_theme()

    # عملية localStorage واحدة فقط لكل تشغيل (تفاديًا لتعارض المفاتيح):
    if st.session_state.pop("_clear_pending", False):
        persist.clear()
    elif st.session_state.pop("_persist_pending", False):
        persist.save()
    else:
        persist.restore()

    if not st.session_state.get("access_token"):
        auth_screen()
        return

    if not st.session_state.get("user"):
        _load_user()

    with st.sidebar:
        st.markdown(
            '<div class="bm-brand"><div class="logo">BenchMind</div>'
            f'<div class="sub">{t("brand_sub")}</div></div>'
            '<div class="bm-rule"></div>', unsafe_allow_html=True)

        user = st.session_state.get("user", {})
        st.markdown(
            f'<div class="bm-userline">{user.get("email", "")} · '
            f'{user.get("role", "")}</div>', unsafe_allow_html=True)
        st.markdown('<div class="bm-rule"></div>', unsafe_allow_html=True)

        # الخيارات = مفاتيح ثابتة، والعرض مترجم — يحفظ الصفحة الحالية عند تبديل اللغة
        keys = [key for key, _ in PAGES]
        choice_key = st.radio("nav", keys, format_func=t,
                              label_visibility="collapsed", key="nav_choice")
        func = dict(PAGES)[choice_key]

        st.markdown('<div class="bm-rule"></div>', unsafe_allow_html=True)
        project_selector()
        st.markdown('<div class="bm-rule"></div>', unsafe_allow_html=True)
        language_toggle("lang_side")
        if st.button(t("sign_out"), width="stretch"):
            api.logout()
            st.session_state["_clear_pending"] = True
            st.rerun()

    func()


if __name__ == "__main__":
    main()
