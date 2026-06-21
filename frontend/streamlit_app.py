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
    if container.button(t("prepare_x", label=label), key=f"prep_{skey}",
                        use_container_width=True):
        ok, content, _ = api.export_run(pid, rid, fmt)
        if ok:
            st.session_state[skey] = content
        else:
            container.error(content)
    if st.session_state.get(skey):
        container.download_button(
            t("download_x", label=label), st.session_state[skey],
            file_name=f"run_{rid[:8]}.{ext}", key=f"dl_{skey}",
            use_container_width=True)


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

    with st.expander(t("create_dataset"), expanded=False):
        with st.form("create_dataset"):
            name = st.text_input(t("name"))
            task = st.selectbox(t("task_type"), TASK_TYPES)
            desc = st.text_area(t("description_opt"))
            st.caption(t("hf_import_caption"))
            hf = st.text_input(t("hf_identifier"), placeholder="truthfulqa/truthful_qa")
            if st.form_submit_button(t("create_btn")) and name:
                body = {"name": name, "task_type": task, "description": desc or None}
                if hf:
                    body["hf_identifier"] = hf
                ok, data = api.create_dataset(pid, body)
                if ok:
                    st.success(t("created"))
                    st.rerun()
                else:
                    st.error(data)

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
        flag = (badge(t("imported"), "#34D399") if imported
                else badge(t("not_imported"), "#F59E0B"))
        title = f'{d["name"]} &nbsp; {badge(d["task_type"], VIOLET["500"])}'
        meta = (f'{t("rows")}: {d.get("row_count", 0)} &nbsp;·&nbsp; {flag} '
                f'&nbsp;·&nbsp; {t("version")} {d.get("version", 1)}')
        card(title, meta, d["id"])
        if d.get("hf_identifier") and not imported:
            with st.expander(t("import_from_hf", name=d["name"])):
                with st.form(f"imp_{d['id']}"):
                    subset = st.text_input("Subset", key=f"sub_{d['id']}")
                    split = st.text_input("Split", value="validation", key=f"spl_{d['id']}")
                    max_rows = st.number_input(t("max_rows"), 1, 200000, 100,
                                               key=f"mr_{d['id']}")
                    if st.form_submit_button(t("import_btn")):
                        body = {"hf_identifier": d["hf_identifier"], "split": split,
                                "max_rows": int(max_rows)}
                        if subset:
                            body["subset"] = subset
                        ok2, data2 = api.import_huggingface(pid, d["id"], body)
                        if ok2:
                            st.success(t("import_started"))
                        else:
                            st.error(data2)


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
    st.caption(t("tpl_caption") + ' [{"metric": "exact_match"}, {"metric": "bleu"}]')
    with st.expander(t("create_tpl"), expanded=False):
        with st.form("create_tpl"):
            name = st.text_input(t("name"))
            desc = st.text_input(t("description_opt"))
            metrics_raw = st.text_area(
                t("metrics_json"), height=140,
                value='[{"metric": "exact_match"}, {"metric": "bleu"}]')
            if st.form_submit_button(t("create_btn")) and name:
                import json
                try:
                    metric_configs = json.loads(metrics_raw)
                except json.JSONDecodeError as e:
                    st.error(f"{t('invalid_json')}: {e}")
                    metric_configs = None
                if metric_configs is not None:
                    ok, data = api.create_eval_template({
                        "name": name, "description": desc or None,
                        "metric_configs": metric_configs})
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
    page_header(t("run_eyebrow"), t("nav_runs"), t("run_sub"))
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
    ("nav_comparison", page_comparison),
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
        if st.button(t("sign_out"), use_container_width=True):
            api.logout()
            st.session_state["_clear_pending"] = True
            st.rerun()

    func()


if __name__ == "__main__":
    main()
