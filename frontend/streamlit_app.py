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
from i18n import t as _i18n_t


def t(key: str, **kwargs) -> str:
    """Safe translation wrapper. Falls back to the key if i18n.py lacks a label."""
    try:
        return _i18n_t(key, **kwargs)
    except Exception:
        if kwargs:
            try:
                return str(key).format(**kwargs)
            except Exception:
                return str(key)
        return str(key)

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

def page_header(eyebrow: str, title: str, subtitle: str = "") -> None:
    sub = f'<p>{subtitle}</p>' if subtitle else ""
    st.markdown(
        f'<div class="bm-hero"><div class="bm-eyebrow">{eyebrow}</div>'
        f'<h1>{title}</h1>{sub}</div>',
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
    idline = f'<div class="id">ID: {id_value}</div>' if id_value else ""
    meta = f'<div class="m">{meta_html}</div>' if meta_html else ""
    st.markdown(
        f'<div class="bm-card"><div class="t">{title_html}</div>{meta}{idline}</div>',
        unsafe_allow_html=True,
    )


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
                      use_container_width=True) and not active:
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
        page_header(t("auth_eyebrow"), "BenchMind", t("auth_sub"))

        tab_login, tab_register = st.tabs([t("tab_login"), t("tab_register")])

        with tab_login:
            with st.form("login_form"):
                email = st.text_input(t("email"), key="li_email")
                password = st.text_input(t("password"), type="password", key="li_pwd")
                submitted = st.form_submit_button(t("login_btn"), use_container_width=True)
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
                submitted = st.form_submit_button(t("register_btn"), use_container_width=True)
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

    if container.button(t("prepare_x", label=label), key=f"prep_{skey}", use_container_width=True):
        ok, content, _ = api.export_run(pid, rid, fmt)
        if ok:
            st.session_state[skey] = content
            st.session_state[f"{skey}_ready"] = True
            container.success(f"{label} is ready. Click download below.")
        else:
            container.error(content)

        if skey in st.session_state and st.session_state[skey] is not None:
            content = st.session_state[skey]

            if isinstance(content, str):
                content = content.encode("utf-8")

            container.caption(f"File size: {len(content)} bytes")

            container.download_button(
                label=f"Download {label}",
                data=content,
                file_name=f"run_{rid[:8]}_{fmt}.{ext}",
                mime="application/jsonl" if ext == "jsonl" else "application/octet-stream",
                key=f"dl_{skey}",
                use_container_width=True,
            )


# ─────────────────────────────────────────────────────────────────────────────
# الصفحات
# ─────────────────────────────────────────────────────────────────────────────

def page_dashboard():
    page_header(t("dash_eyebrow"), t("nav_dashboard"), t("dash_sub"))
    days = st.selectbox(t("time_range"), [7, 30, 90],
                        format_func=lambda d: t("last_n_days", d=d))
    ok, data = api.usage_summary(days)
    if not ok:
        st.error(f"{t('fetch_summary_failed')}: {data}")
        return

    totals = data.get("totals", data)
    c1, c2, c3, c4 = st.columns(4)
    c1.metric(t("m_total_cost"), f"${float(totals.get('cost_usd', 0)):.4f}")
    c2.metric(t("m_input_tokens"), f"{int(totals.get('input_tokens', 0)):,}")
    c3.metric(t("m_output_tokens"), f"{int(totals.get('output_tokens', 0)):,}")
    c4.metric(t("m_models_count"), len(data.get("by_model", [])))

    by_model = data.get("by_model", [])
    if by_model:
        st.markdown(f"### {t('breakdown_by_model')}")
        st.dataframe(by_model, use_container_width=True, hide_index=True)

    per_day = data.get("per_day") or data.get("daily")
    if per_day:
        st.markdown(f"### {t('daily_spend')}")
        try:
            import pandas as pd
            df = pd.DataFrame(per_day)
            if "day" in df and "cost_usd" in df:
                st.bar_chart(df.set_index("day")["cost_usd"], color=VIOLET["500"])
        except Exception:
            st.json(per_day)


def page_projects():
    page_header(t("proj_eyebrow"), t("nav_projects"), t("proj_sub"))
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
        st.info(t("no_projects"))
        return
    for p in items:
        card(p["name"], p.get("description") or "—", p["id"])


def page_datasets():
    proj = require_project()
    if not proj:
        return

    page_header(t("data_eyebrow"), t("nav_datasets"), t("data_sub"))
    pid = proj["id"]

    st.subheader("Create or Import Dataset")

    source = st.selectbox(
        "Dataset Source",
        [
            "Generate Synthetic Dataset",
            "Generate From Documents",
            "Upload Dataset JSON",
            "Import From Hugging Face",
        ],
    )

    task = st.selectbox("Task Type", TASK_TYPES)

    if source == "Generate Synthetic Dataset":
        with st.form("generate_synthetic_dataset"):
            name = st.text_input("Dataset Name", value="synthetic-dataset")
            domain = st.text_input("Domain", value="Artificial Intelligence")
            difficulty = st.selectbox("Difficulty", ["easy", "medium", "hard", "mixed"])
            count = st.number_input("Questions Count", 1, 100, 10)
            generator_provider = st.selectbox(
                "Generator Provider",
                ["groq", "openai", "anthropic", "mock"],
                index=0,
            )
            generator_model = st.text_input("Generator Model", value="llama-3.3-70b-versatile")
            instructions = st.text_area("Extra Instructions", value="")

            if st.form_submit_button("Generate Dataset"):
                ok, data = api.generate_dataset(pid, {
                    "name": name,
                    "domain": domain,
                    "count": int(count),
                    "difficulty": difficulty,
                    "task_type": task,
                    "generator_model": generator_model,
                    "provider": generator_provider,
                    "instructions": instructions,
                })
                if ok:
                    st.success("Dataset generated.")
                    # st.rerun()
                else:
                    st.error("Failed to generate dataset.")
                    st.write(data)

    elif source == "Generate From Documents":
        name = st.text_input("Dataset Name", value="generated-rag-dataset")
        questions_per_doc = st.number_input("Questions Per Document", 1, 50, 5)
        generator_provider = st.selectbox(
            "Generator Provider",
            ["groq", "openai", "anthropic", "mock"],
            index=0,
            key="docs_generator_provider",
        )
        generator_model = st.text_input("Generator Model", value="gpt-4o-mini")
        uploaded_files = st.file_uploader(
            "Upload TXT or PDF documents",
            type=["txt", "pdf"],
            accept_multiple_files=True,
        )

        if st.button("Generate Dataset From Documents", use_container_width=True):
            if not uploaded_files:
                st.error("Upload at least one document.")
            else:
                files = [
                    ("files", (f.name, f.getvalue(), f.type or "application/octet-stream"))
                    for f in uploaded_files
                ]

                ok, data = api.generate_dataset_from_docs(
                    pid,
                    {
                        "name": name,
                        "questions_per_doc": int(questions_per_doc),
                        "generator_model": generator_model,
                        "provider": generator_provider,
                        "task_type": task,
                    },
                    files,
                )

                if ok:
                    st.success("Dataset generated from documents.")
                    st.rerun()
                else:
                    st.error("Failed to generate dataset from documents.")
                    st.write(data)

    elif source == "Upload Dataset JSON":
        with st.form("create_upload_dataset"):
            name = st.text_input("Dataset Name", value="uploaded-dataset")
            desc = st.text_area("Description")
            if st.form_submit_button("Create Dataset Record"):
                ok, data = api.create_dataset(pid, {
                    "name": name,
                    "description": desc or None,
                    "task_type": task,
                })
                if ok:
                    st.session_state["upload_dataset_id"] = data.get("id")
                    st.success("Dataset record created.")
                else:
                    st.error(data)

        uploaded_json = st.file_uploader("Upload JSON file", type=["json"])
        dataset_id = st.session_state.get("upload_dataset_id")

        if dataset_id:
            st.info(f"Selected dataset ID: {dataset_id}")

        if st.button("Import JSON Into Dataset", use_container_width=True):
            if not dataset_id:
                st.error("Create a dataset record first.")
            elif not uploaded_json:
                st.error("Upload a JSON file first.")
            else:
                ok, data = api.import_json_dataset(
                    pid,
                    dataset_id,
                    uploaded_json.name,
                    uploaded_json.getvalue(),
                )
                st.success("JSON imported.") if ok else st.error(data)
                if ok:
                    st.rerun()

    elif source == "Import From Hugging Face":
        with st.form("create_hf_dataset"):
            name = st.text_input("Dataset Name", value="huggingface-dataset")
            desc = st.text_area("Description", value="Imported from Hugging Face")
            hf_identifier = st.text_input("HF Identifier", value="truthfulqa/truthful_qa")
            subset = st.text_input("Subset", value="")
            split = st.text_input("Split", value="validation")
            max_rows = st.number_input("Max Rows", 1, 1000, 100)

            if st.form_submit_button("Create and Import"):
                ok, data = api.create_dataset(pid, {
                    "name": name,
                    "description": desc or None,
                    "task_type": task,
                    "hf_identifier": hf_identifier,
                    "hf_subset": subset or None,
                    "hf_split": split,
                })

                if not ok:
                    st.error(data)
                else:
                    dataset_id = data.get("id")
                    ok2, data2 = api.import_huggingface(pid, dataset_id, {
                        "hf_identifier": hf_identifier,
                        "subset": subset or None,
                        "split": split,
                        "max_rows": int(max_rows),
                    })
                    st.success("Hugging Face import started.") if ok2 else st.error(data2)
                    if ok2:
                        st.rerun()

    st.markdown("---")
    st.subheader("Existing Datasets")

    ok, data = api.list_datasets(pid)
    if not ok:
        st.error(data)
        return

    items = data.get("items", [])
    if not items:
        st.info(t("no_datasets"))
        return

    for d in items:
        imported = d.get("is_imported")
        flag = badge(t("imported"), "#34D399") if imported else badge(t("not_imported"), "#F59E0B")
        title = f'{d["name"]} &nbsp; {badge(d["task_type"], VIOLET["500"])}'
        ok_rows_count, rows_count_data = api.list_rows(pid, d["id"], page=1, page_size=100)
        actual_rows = len(rows_count_data.get("items", [])) if ok_rows_count else d.get("row_count", 0)
        meta = (
            f'{t("rows")}: {actual_rows} &nbsp;·&nbsp; {flag} '
            f'&nbsp;·&nbsp; {t("version")} {d.get("version", 1)}'
        )
        card(title, meta, d["id"])

        with st.expander(f"Preview rows for {d['name']}"):
            ok_rows, rows_data = api.list_rows(pid, d["id"], page=1, page_size=20)
            if ok_rows:
                rows = rows_data.get("items", [])
                if rows:
                    import pandas as pd
                    st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
                else:
                    st.info("No rows found.")
            else:
                st.error(rows_data)


def page_prompts():
    proj = require_project()
    if not proj:
        return
    page_header(t("prompt_eyebrow"), t("nav_prompts"), t("prompt_sub"))
    pid = proj["id"]

    with st.expander(t("create_prompt"), expanded=False):
        with st.form("create_prompt"):
            name = st.text_input(t("prompt_name"))
            content = st.text_area(t("prompt_content"), height=160,
                                   placeholder=t("prompt_placeholder"))
            msg = st.text_input(t("commit_message"), t("first_version"))
            submitted = st.form_submit_button(t("create_btn"))

            if submitted:
                if not name.strip():
                    st.error("Prompt name is required.")
                elif not content.strip():
                    st.error("Prompt content is required.")
                else:
                    ok, data = api.create_prompt(pid, {
                        "name": name.strip(),
                        "content": content,
                        "commit_message": msg or None,
                    })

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
        st.info(t("no_prompts"))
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
    page_header(t("model_eyebrow"), t("nav_models"), t("model_sub"))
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
        st.info(t("no_models"))
        return
    for m in items:
        title = f'{m["name"]} &nbsp; {badge(m["provider"], VIOLET["500"])}'
        meta = f'{t("model_label")}: {m["model_name"]} &nbsp;·&nbsp; {t("version")} {m.get("version", 1)}'
        card(title, meta, m["id"])


def page_eval_templates():
    page_header(t("tpl_eyebrow"), t("nav_templates"), t("tpl_sub"))
    st.caption("Create reusable metric sets for Standard LLM, RAG, safety, and cost evaluation.")

    metric_groups = {
        "Standard LLM": [
            "exact_match", "token_f1", "rougeL", "bleu", "classification_accuracy",
        ],
        "LLM-as-a-Judge": [
            "faithfulness", "answer_relevance", "coherence", "conciseness",
        ],
        "Safety and Fairness": [
            "toxicity", "bias", "guardrail_compliance", "safety_compliance",
        ],
        "RAG End-to-End": [
            "rag_faithfulness", "rag_answer_relevance", "rag_hallucination",
        ],
        "Operational": [
            "latency_ms", "cost_usd", "latency_score", "cost_efficiency",
        ],
    }

    presets = {
        "Standard LLM Evaluation": [
            "exact_match", "token_f1", "rougeL", "bleu", "latency_ms", "cost_usd",
        ],
        "RAG End-to-End Evaluation": [
            "rag_faithfulness", "rag_answer_relevance", "rag_hallucination", "latency_ms", "cost_usd",
        ],
        "Safety Evaluation": [
            "toxicity", "bias", "guardrail_compliance", "safety_compliance",
        ],
        "Full BenchMind Evaluation": [
            "exact_match", "token_f1", "rougeL", "faithfulness", "answer_relevance",
            "toxicity", "bias", "guardrail_compliance", "rag_faithfulness",
            "rag_answer_relevance", "rag_hallucination", "latency_ms", "cost_usd",
        ],
    }

    with st.expander(t("create_tpl"), expanded=False):
        name = st.text_input(t("name"), value="Full BenchMind Evaluation")
        desc = st.text_input(t("description_opt"), value="Standard LLM + RAG + safety + operational metrics")
        preset_name = st.selectbox("Metric preset", list(presets.keys()))
        selected_metrics = set(presets[preset_name])

        st.markdown("##### Select metrics")
        for group, metrics in metric_groups.items():
            st.markdown(f"**{group}**")
            cols = st.columns(2)
            for i, metric in enumerate(metrics):
                checked = metric in selected_metrics
                if cols[i % 2].checkbox(metric, value=checked, key=f"metric_{group}_{metric}"):
                    selected_metrics.add(metric)
                else:
                    selected_metrics.discard(metric)

        extra_metric = st.text_input("Add custom metric name", value="")
        if extra_metric.strip():
            selected_metrics.add(extra_metric.strip())

        metric_configs = [{"metric": m} for m in sorted(selected_metrics)]
        st.caption("Preview metric configs")
        st.json(metric_configs)

        if st.button(t("create_btn"), use_container_width=True):
            if not name.strip():
                st.error("Template name is required.")
            elif not metric_configs:
                st.error("Select at least one metric.")
            else:
                ok, data = api.create_eval_template({
                    "name": name.strip(),
                    "description": desc or None,
                    "metric_configs": metric_configs,
                })
                if ok:
                    st.success(t("created"))
                    st.rerun()
                else:
                    st.error(data)

    ok, data = api.list_eval_templates()
    if not ok:
        st.error(data)
        return
    items = data.get("items", [])
    if not items:
        st.info(t("no_templates"))
        return
    for tpl in items:
        metrics = ", ".join(m.get("metric", str(m)) for m in tpl.get("metric_configs", []))
        meta = f'{tpl.get("description") or "—"}<br>{t("metrics")}: {metrics or "—"}'
        card(tpl["name"], meta, tpl["id"])


def page_runs():
    proj = require_project()
    if not proj:
        return
    page_header(t("run_eyebrow"), "Standard LLM Evaluation", "Evaluate a model against a dataset using a prompt and reusable metric template.")
    pid = proj["id"]

    st.info("For RAG End-to-End and RAG configuration testing, use the RAG Comparison page. This page is for standard LLM evaluation.")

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

    ok, data = api.list_runs(pid)
    if not ok:
        st.error(data)
        return
    items = data.get("items", [])
    if not items:
        st.info(t("no_runs"))
        return

    if st.button(t("refresh_status")):
        st.rerun()

    for r in items:
        total = r.get("total_rows", 0) or 0
        done = r.get("processed_rows", 0) or 0
        pct = (done / total) if total else 0
        title = f'{t("run_title", id=r["id"][:8])} &nbsp; {status_badge(r.get("status", ""))}'
        meta = f'{t("processed")}: {done}/{total} &nbsp;·&nbsp; {t("failed")}: {r.get("failed_rows", 0)}'
        card(title, meta)
        if total:
            st.progress(min(pct, 1.0))
        if r.get("error_message"):
            st.error(r["error_message"])

        if r.get("status") == "completed":
            rid = r["id"]
            with st.expander(t("run_analytics_exp", id=rid[:8])):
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
                            st.bar_chart(df.set_index("metric_name")["mean"],
                                         color=VIOLET["500"])
                        st.dataframe(summaries, use_container_width=True, hide_index=True)

                    st.markdown(f"##### {t('download_reports')}")
                    d1, d2, d3 = st.columns(3)
                    export_button(d1, pid, rid, "pdf", "PDF", "pdf")
                    export_button(d2, pid, rid, "xlsx", "Excel", "xlsx")
                    export_button(d3, pid, rid, "plots", t("plots"), "zip")

                    st.markdown("##### Fine-tuning exports")
                    f1, f2 = st.columns(2)
                    export_button(f1, pid, rid, "finetune", "Fine-tune JSONL", "jsonl")
                    export_button(f2, pid, rid, "preference", "Preference JSONL", "jsonl")
                else:
                    st.error(a)


def page_comparison():
    proj = require_project()
    if not proj:
        return
    page_header(t("cmp_eyebrow"), t("nav_comparison"), t("cmp_sub"))
    pid = proj["id"]
    ok, data = api.list_runs(pid)
    runs = [r for r in data.get("items", []) if r.get("status") == "completed"] if ok else []
    if len(runs) < 2:
        st.info(t("need_two_runs"))
        return
    labels = {f'{r["id"][:8]} · {r.get("model_name", "?")}': r["id"] for r in runs}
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
        st.info(t("no_compare_results"))
        return
    import pandas as pd
    df = pd.DataFrame(rows)
    st.dataframe(df, use_container_width=True, hide_index=True)
    for col in ("faithfulness", "answer_relevance", "coherence", "rougeL", "token_f1"):
        if col in df.columns and df[col].apply(lambda v: isinstance(v, (int, float))).any():
            st.caption(t("compare_of", col=col))
            st.bar_chart(df.set_index("model_name")[col], color=VIOLET["500"])
            break


def _recommend_from_analytics(a: dict) -> list[str]:
    recs: list[str] = []
    err = float(a.get("error_rate", 0) or 0)
    cost = float(a.get("total_cost_usd", 0) or 0)
    latency = float(a.get("mean_latency_ms", 0) or 0)
    summaries = a.get("metric_summaries", []) or []
    means = {m.get("metric_name"): m.get("mean") for m in summaries if isinstance(m, dict)}

    if err > 0.05:
        recs.append("Reduce failed rows by checking model credentials, prompt variables, and API rate limits.")
    if latency > 3000:
        recs.append("Latency is high. Try a faster model, lower max tokens, or fewer retrieved chunks.")
    if cost > 1:
        recs.append("Cost is increasing. Compare a smaller model or export hard cases for fine-tuning.")

    for key in ("rag_hallucination", "hallucination"):
        val = means.get(key)
        if isinstance(val, (int, float)) and val > 0.35:
            recs.append("Hallucination is high. Improve grounding with better retrieval, stricter prompt instructions, or higher quality context.")

    for key in ("rag_answer_relevance", "answer_relevance", "faithfulness", "rag_faithfulness"):
        val = means.get(key)
        if isinstance(val, (int, float)) and val < 0.70:
            recs.append(f"{key} is below target. Review low-scoring rows and refine the prompt, dataset, or retrieval settings.")

    if not recs:
        recs.append("The run looks stable. Compare it with another model or RAG configuration before final selection.")
    return recs


def page_recommendations():
    proj = require_project()
    if not proj:
        return
    page_header("INSIGHTS", "Recommendations", "Review completed runs, identify weak points, and export improvement artifacts.")
    pid = proj["id"]

    ok, data = api.list_runs(pid)
    if not ok:
        st.error(data)
        return
    runs = [r for r in data.get("items", []) if r.get("status") == "completed"]
    if not runs:
        st.info("No completed runs yet. Run a standard or RAG evaluation first.")
        return

    labels = {f'{r["id"][:8]} · {r.get("model_name", "model")}': r["id"] for r in runs}
    chosen = st.selectbox("Completed run", list(labels))
    rid = labels[chosen]

    ok_a, analytics = api.run_analytics(pid, rid)
    if not ok_a:
        st.error(analytics)
        return

    c1, c2, c3 = st.columns(3)
    c1.metric("Total cost", f"${float(analytics.get('total_cost_usd', 0)):.4f}")
    c2.metric("Mean latency", f"{float(analytics.get('mean_latency_ms', 0)):.0f} ms")
    c3.metric("Error rate", f"{float(analytics.get('error_rate', 0)) * 100:.1f}%")

    summaries = analytics.get("metric_summaries", []) or []
    if summaries:
        import pandas as pd
        st.markdown("### Metric summary")
        st.dataframe(pd.DataFrame(summaries), use_container_width=True, hide_index=True)

    recs = _recommend_from_analytics(analytics)
    st.markdown("### Recommended actions")
    for i, rec in enumerate(recs, 1):
        st.write(f"{i}. {rec}")

    report_md = "# BenchMind Recommendations\n\n"
    report_md += f"Run ID: {rid}\n\n"
    report_md += "## Recommended actions\n"
    for i, rec in enumerate(recs, 1):
        report_md += f"{i}. {rec}\n"

    st.download_button(
        "Download recommendations markdown",
        report_md.encode("utf-8"),
        file_name=f"recommendations_{rid[:8]}.md",
        mime="text/markdown",
        use_container_width=True,
    )

    st.markdown("### Export artifacts")
    e1, e2, e3 = st.columns(3)
    export_button(e1, pid, rid, "pdf", "PDF report", "pdf")
    export_button(e2, pid, rid, "finetune", "Fine-tune JSONL", "jsonl")
    export_button(e3, pid, rid, "preference", "Preference JSONL", "jsonl")

def page_calibration():
    page_header(t("cal_eyebrow"), t("nav_calibration"), t("cal_sub"))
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
    o = data.get("overall", {})
    kappa = o.get("cohen_kappa")
    c1, c2, c3 = st.columns(3)
    c1.metric(t("cal_n"), data.get("n"))
    c2.metric("Cohen's κ", f"{kappa:.3f}" if isinstance(kappa, (int, float)) else "—")
    c3.metric(t("cal_verdict"), str(data.get("verdict", "—")).replace("_", " "))
    per = data.get("per_metric", {})
    if per:
        import pandas as pd
        rows = [{"metric": k, "pearson": v.get("pearson"), "kappa": v.get("cohen_kappa"),
                 "mae": v.get("mae"), "agreement": v.get("agreement_rate")}
                for k, v in per.items()]
        st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)


def page_rag_comparison():
    proj = require_project()
    if not proj:
        return

    page_header("RAG", "RAG End-to-End & Retrieval Configuration", "Upload documents, compare chunking/retrieval settings, evaluate grounded answers, and rank the best setup.")
    pid = proj["id"]
    st.info("This page covers RAG end-to-end evaluation and retrieval configuration comparison. Use provider='mock' when you want a low-cost retrieval-focused check without paying for final answer generation.")

    st.subheader("1. Upload RAG Document")

    rag_file = st.file_uploader(
        "Upload TXT or PDF",
        type=["txt", "pdf"],
        accept_multiple_files=False,
    )

    if st.button("Upload Document and Create Collection", use_container_width=True):
        if not rag_file:
            st.error("Upload one TXT or PDF file first.")
        else:
            import io
            import time
            from pypdf import PdfReader

            collection_name = f"rag-collection-{int(time.time())}"

            ok, coll = api.create_document_collection({
                "name": collection_name,
                "description": f"Auto-created from {rag_file.name}",
            })

            if not ok:
                st.error(coll)
                return

            collection_id = coll.get("id")
            st.session_state["rag_collection_id"] = collection_id

            raw = rag_file.getvalue()
            filename = rag_file.name

            if filename.lower().endswith(".pdf"):
                reader = PdfReader(io.BytesIO(raw))
                content = "\n".join(page.extract_text() or "" for page in reader.pages)
            else:
                content = raw.decode("utf-8", errors="ignore")

            if not content.strip():
                st.error("No readable text was extracted from the document.")
                return

            ok, doc = api.add_document_to_collection(collection_id, {
                "filename": filename,
                "content": content,
                "metadata": {
                    "source": "streamlit_upload",
                    "file_type": filename.split(".")[-1].lower(),
                },
            })

            if ok:
                st.success("Document uploaded and saved.")
                st.code(collection_id)
            else:
                st.error(doc)

    collection_id = st.session_state.get("rag_collection_id")
    if collection_id:
        ok, docs = api.list_collection_documents(collection_id)
        if ok:
            st.caption("Uploaded collection documents")
            st.dataframe(docs.get("items", []), use_container_width=True, hide_index=True)

    st.markdown("---")
    st.subheader("2. Select Dataset and Prompt")

    ds_ok, ds = api.list_datasets(pid)
    pr_ok, pr = api.list_prompts(pid)

    datasets = {d["name"]: d["id"] for d in ds.get("items", [])} if ds_ok else {}
    prompts = {p["name"]: p["id"] for p in pr.get("items", [])} if pr_ok else {}

    if not datasets:
        st.warning("Create a dataset first.")
        return

    if not prompts:
        st.warning("Create a prompt first.")
        return

    dataset_name = st.selectbox("Dataset", list(datasets))
    prompt_name = st.selectbox("Prompt Template", list(prompts))

    dataset_id = datasets[dataset_name]
    prompt_template_id = prompts[prompt_name]

    st.markdown("---")
    st.subheader("3. Configure RAG Matrix")

    chunk_sizes = st.multiselect("Chunk Sizes", [256, 512, 800, 1024], default=[512])
    chunk_overlaps = st.multiselect("Chunk Overlaps", [0, 64, 120, 150, 200], default=[64])
    top_ks = st.multiselect("Top K", [1, 3, 5, 10], default=[3])
    embedding_models = st.multiselect(
        "Embedding Models",
        ["BAAI/bge-small-en-v1.5", "all-MiniLM-L6-v2", "text-embedding-3-small"],
        default=["BAAI/bge-small-en-v1.5"],
    )

    llm_provider = st.selectbox("LLM Provider", ["openai", "groq", "anthropic", "ollama", "mock"])
    default_model = {
        "openai": "gpt-4o-mini",
        "groq": "llama-3.3-70b-versatile",
        "anthropic": "claude-haiku-4-5-20251001",
        "ollama": "llama3.1",
        "mock": "mock",
    }.get(llm_provider, "gpt-4o-mini")

    llm_model = st.text_input("LLM Model", value=default_model)

    expected_runs = len(chunk_sizes) * len(chunk_overlaps) * len(top_ks) * len(embedding_models)
    st.caption(f"This will launch {expected_runs} run(s).")

    if st.button("Launch RAG Comparison", use_container_width=True):
        if not collection_id:
            st.error("Upload a RAG document first.")
            return

        body = {
            "collection_id": collection_id,
            "dataset_id": dataset_id,
            "prompt_template_id": prompt_template_id,
            "chunk_sizes": chunk_sizes,
            "chunk_overlaps": chunk_overlaps,
            "top_ks": top_ks,
            "embedding_models": embedding_models,
            "llm_provider": llm_provider,
            "llm_model": llm_model,
            "experiment_name": "rag-config-comparison",
        }

        ok, data = api.launch_rag_comparison(pid, body)

        if ok:
            runs = data.get("runs", [])
            st.session_state["rag_run_ids"] = [r["run_id"] for r in runs]
            st.success(f"Launched {len(runs)} RAG run(s).")
            st.dataframe(runs, use_container_width=True, hide_index=True)
        else:
            st.error(data)

    st.markdown("---")
    st.subheader("4. Check Progress")

    run_ids_text = st.text_area(
        "RAG Run IDs",
        value="\n".join(st.session_state.get("rag_run_ids", [])),
        height=120,
    )

    run_ids = [x.strip() for x in run_ids_text.splitlines() if x.strip()]
    st.session_state["rag_run_ids"] = run_ids

    if st.button("Check All Runs Progress", use_container_width=True):
        rows = []

        for rid in run_ids:
            ok, data = api.run_progress(pid, rid)
            if ok:
                rows.append({
                    "run_id": rid,
                    "status": data.get("status"),
                    "processed_rows": data.get("processed_rows"),
                    "total_rows": data.get("total_rows"),
                    "failed_rows": data.get("failed_rows"),
                })
            else:
                rows.append({
                    "run_id": rid,
                    "status": "error",
                    "processed_rows": None,
                    "total_rows": None,
                    "failed_rows": None,
                })

        st.session_state["rag_progress_rows"] = rows

    if st.session_state.get("rag_progress_rows"):
        import pandas as pd
        df = pd.DataFrame(st.session_state["rag_progress_rows"])
        st.dataframe(df, use_container_width=True, hide_index=True)

    st.markdown("---")
    st.subheader("5. Rank Configurations")

    if st.button("Rank RAG Configs", use_container_width=True):
        if not run_ids:
            st.error("Launch RAG Comparison first.")
            return

        ok, data = api.rank_rag_configs(pid, run_ids)

        if not ok:
            st.error(data)
            return

        rankings = data.get("rankings", [])
        best = data.get("best_config")

        if rankings:
            st.dataframe(rankings, use_container_width=True, hide_index=True)

        if best:
            st.success("Best configuration found.")
            c1, c2, c3, c4 = st.columns(4)
            c1.metric("Rank", best.get("rank"))
            c2.metric("Chunk Size", best.get("chunk_size"))
            c3.metric("Top K", best.get("top_k"))
            c4.metric("Score", best.get("composite_score"))

            st.write("Chunk Overlap:", best.get("chunk_overlap"))
            st.write("Embedding Model:", best.get("embedding_model"))
            st.write("RAG Faithfulness:", best.get("rag_faithfulness"))
            st.write("RAG Hallucination:", best.get("rag_hallucination"))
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
    ("nav_rag", page_rag_comparison),
    ("nav_comparison", page_comparison),
    ("nav_recommendations", page_recommendations),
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
        if st.button(t("sign_out"), use_container_width=True):
            api.logout()
            st.session_state["_clear_pending"] = True
            st.rerun()

    func()


if __name__ == "__main__":
    main()
