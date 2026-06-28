"""
دعم لغتين (عربي / إنجليزي) — Internationalization for the BenchMind UI.

الاستخدام:  i18n.t("key")  أو  i18n.t("key", name="x")
اللغة تُحفظ في st.session_state["lang"] ("ar" | "en").
"""
from __future__ import annotations

import streamlit as st

LANGS = {"ar": "العربية", "en": "English"}
DEFAULT_LANG = "ar"


def get_lang() -> str:
    return st.session_state.get("lang", DEFAULT_LANG)


def is_rtl() -> bool:
    return get_lang() == "ar"


def t(key: str, **kw) -> str:
    entry = S.get(key)
    if entry is None:
        return key
    s = entry.get(get_lang()) or entry.get("ar") or key
    return s.format(**kw) if kw else s


# مفاتيح الترجمة: {key: {"ar": ..., "en": ...}}
S: dict[str, dict[str, str]] = {
    # ── عام ──────────────────────────────────────────────────────────────
    "brand_sub":            {"ar": "منصّة تقييم النماذج", "en": "LLM Evaluation Platform"},
    "language":             {"ar": "اللغة", "en": "Language"},
    "create_btn":           {"ar": "إنشاء", "en": "Create"},
    "save_btn":             {"ar": "حفظ", "en": "Save"},
    "name":                 {"ar": "الاسم", "en": "Name"},
    "description_opt":      {"ar": "الوصف (اختياري)", "en": "Description (optional)"},
    "created":              {"ar": "تم الإنشاء", "en": "Created"},
    "saved":                {"ar": "تم الحفظ", "en": "Saved"},
    "version":              {"ar": "إصدار", "en": "Version"},

    # ── المصادقة ─────────────────────────────────────────────────────────
    "conn_settings":        {"ar": "إعدادات الاتصال", "en": "Connection settings"},
    "api_url":              {"ar": "عنوان الـ API", "en": "API URL"},
    "auth_eyebrow":         {"ar": "منصّة تقييم نماذج اللغة", "en": "Language Model Evaluation"},
    "auth_sub":             {"ar": "سجّل دخولك للوصول إلى مساحة العمل",
                             "en": "Sign in to access your workspace"},
    "tab_login":            {"ar": "تسجيل الدخول", "en": "Sign in"},
    "tab_register":         {"ar": "حساب جديد", "en": "New account"},
    "email":                {"ar": "البريد الإلكتروني", "en": "Email"},
    "password":             {"ar": "كلمة المرور", "en": "Password"},
    "login_btn":            {"ar": "دخول", "en": "Log in"},
    "login_failed":         {"ar": "فشل الدخول", "en": "Login failed"},
    "workspace_name":       {"ar": "اسم مساحة العمل", "en": "Workspace name"},
    "password_hint":        {"ar": "كلمة المرور (8 أحرف فأكثر)", "en": "Password (8+ characters)"},
    "register_btn":         {"ar": "إنشاء الحساب", "en": "Create account"},
    "account_created":      {"ar": "تم إنشاء الحساب بنجاح", "en": "Account created successfully"},
    "create_failed":        {"ar": "فشل الإنشاء", "en": "Creation failed"},

    # ── التنقّل ──────────────────────────────────────────────────────────
    "nav_dashboard":        {"ar": "لوحة التحكم", "en": "Dashboard"},
    "nav_projects":         {"ar": "المشاريع", "en": "Projects"},
    "nav_datasets":         {"ar": "مجموعات البيانات", "en": "Datasets"},
    "nav_prompts":          {"ar": "القوالب", "en": "Prompts"},
    "nav_models":           {"ar": "النماذج", "en": "Models"},
    "nav_templates":        {"ar": "قوالب التقييم", "en": "Eval Templates"},
    "nav_runs":             {"ar": "التقييمات", "en": "Evaluations"},
    "nav_comparison":       {"ar": "المقارنة", "en": "Comparison"},
    "nav_calibration":      {"ar": "معايرة الحَكَم", "en": "Judge Calibration"},
    "nav_regression":       {"ar": "بوّابة الانحدار", "en": "Regression Gate"},

    "current_project":      {"ar": "المشروع الحالي", "en": "Current project"},
    "no_projects_side":     {"ar": "لا توجد مشاريع — أنشئ مشروعًا أولًا.",
                             "en": "No projects — create one first."},
    "fetch_projects_failed": {"ar": "تعذّر جلب المشاريع", "en": "Failed to fetch projects"},
    "sign_out":             {"ar": "تسجيل الخروج", "en": "Sign out"},
    "select_project_first": {"ar": "اختر مشروعًا من الشريط الجانبي أولًا.",
                             "en": "Select a project from the sidebar first."},

    # ── لوحة التحكم ──────────────────────────────────────────────────────
    "dash_eyebrow":         {"ar": "نظرة عامة", "en": "Overview"},
    "dash_sub":             {"ar": "مؤشّرات الاستهلاك والتكاليف", "en": "Usage and cost metrics"},
    "time_range":           {"ar": "النطاق الزمني", "en": "Time range"},
    "last_n_days":          {"ar": "آخر {d} يوم", "en": "Last {d} days"},
    "fetch_summary_failed": {"ar": "تعذّر جلب الملخّص", "en": "Failed to fetch summary"},
    "m_total_cost":         {"ar": "التكلفة الإجمالية", "en": "Total cost"},
    "m_input_tokens":       {"ar": "توكنات الإدخال", "en": "Input tokens"},
    "m_output_tokens":      {"ar": "توكنات الإخراج", "en": "Output tokens"},
    "m_models_count":       {"ar": "عدد النماذج", "en": "Models"},
    "breakdown_by_model":   {"ar": "التفصيل حسب النموذج", "en": "Breakdown by model"},
    "dash_mock_hint": {"ar": "التكلفة 0$ لأن التشغيلات استخدمت مزوّد mock (مجاني). استخدمي مزوّداً حقيقياً (OpenAI/Groq) لرؤية تكلفة وكمون فعليين.",
                        "en": "Cost is $0 because runs used the mock provider (free). Use a real provider (OpenAI/Groq) to see actual cost and latency."},
    "quality_overview": {"ar": "مؤشرات الجودة", "en": "Quality at a glance"},
    "quality_overview_sub": {"ar": "متوسط أهم المقاييس عبر آخر {n} تشغيل مكتمل",
                              "en": "Average of key metrics across the last {n} completed runs"},
    "cost_by_model":   {"ar": "التكلفة لكل نموذج ($)", "en": "Cost per model ($)"},
    "tokens_by_model": {"ar": "التوكنات لكل نموذج", "en": "Tokens per model"},
    "recent_runs":          {"ar": "أحدث التشغيلات (المشروع الحالي)", "en": "Recent runs (current project)"},
    "select_project_dash":  {"ar": "اختاري مشروعاً من الشريط الجانبي لعرض أحدث تشغيلاته.", "en": "Select a project from the sidebar to see its recent runs."},
    "recent_projects":      {"ar": "أحدث المشاريع", "en": "Recent projects"},
    "col_project_name":     {"ar": "اسم المشروع", "en": "Project name"},
    "col_description":      {"ar": "الوصف", "en": "Description"},
    "col_status":           {"ar": "الحالة", "en": "Status"},
    "col_rows":             {"ar": "الصفوف", "en": "Rows"},
    "col_failed":           {"ar": "أخطاء", "en": "Failed"},
    "col_created":          {"ar": "أُنشئ", "en": "Created"},
    "daily_spend":          {"ar": "الإنفاق اليومي", "en": "Daily spend"},

    # ── المشاريع ─────────────────────────────────────────────────────────
    "proj_eyebrow":         {"ar": "الإدارة", "en": "Management"},
    "proj_sub":             {"ar": "أنشئ مشاريع التقييم وأدِرها",
                             "en": "Create and manage evaluation projects"},
    "create_project":       {"ar": "إنشاء مشروع جديد", "en": "Create new project"},
    "project_name":         {"ar": "اسم المشروع", "en": "Project name"},
    "project_created":      {"ar": "تم إنشاء المشروع", "en": "Project created"},
    "no_projects":          {"ar": "لا توجد مشاريع بعد.", "en": "No projects yet."},

    # ── مجموعات البيانات ─────────────────────────────────────────────────
    "data_eyebrow":         {"ar": "البيانات", "en": "Data"},
    "data_sub":             {"ar": "أنشئ مجموعاتك واستوردها من HuggingFace",
                             "en": "Create datasets and import from HuggingFace"},
    "create_dataset":       {"ar": "إنشاء مجموعة بيانات", "en": "Create dataset"},
    "task_type":            {"ar": "نوع المهمّة", "en": "Task type"},
    "hf_import_caption":    {"ar": "استيراد من HuggingFace (اختياري — يُنفّذ بعد الإنشاء):",
                             "en": "Import from HuggingFace (optional — runs after creation):"},
    "hf_identifier":        {"ar": "معرّف HuggingFace", "en": "HuggingFace identifier"},
    "hf_help": {"ar": "أدخلي معرّف البيانات بصيغة owner/name (مثل: truthfulqa/truthful_qa) — لا رابط المتصفح كامل. تجدينه أعلى صفحة الـ dataset على huggingface.co. (لو لصقتِ الرابط سيُختصر تلقائياً.)",
                 "en": "Enter the dataset id as owner/name (e.g. truthfulqa/truthful_qa) — not the full browser URL. You'll find it at the top of the dataset page on huggingface.co. (Pasting the URL also works — it's auto-trimmed.)"},
    "hf_subset_help": {"ar": "اختياري: اسم النسخة الفرعية (config) للبيانات التي لها أكثر من نسخة، مثل 'multiple_choice'. اتركيه فارغاً إن لم تكن البيانات تحتاجه.",
                        "en": "Optional: the subset/config name for datasets that ship multiple configs (e.g. 'multiple_choice'). Leave empty if the dataset has no subsets."},
    "no_datasets":          {"ar": "لا توجد مجموعات بيانات.", "en": "No datasets."},
    "imported":             {"ar": "مُستوردة", "en": "Imported"},
    "not_imported":         {"ar": "غير مُستوردة", "en": "Not imported"},
    "rows":                 {"ar": "الصفوف", "en": "Rows"},
    "import_from_hf":       {"ar": "استيراد «{name}» من HuggingFace",
                             "en": "Import “{name}” from HuggingFace"},
    "max_rows":             {"ar": "الحد الأقصى للصفوف", "en": "Max rows"},
    "import_btn":           {"ar": "استيراد", "en": "Import"},
    "import_started":       {"ar": "بدأ الاستيراد — حدّث الصفحة بعد قليل.",
                             "en": "Import started — refresh the page shortly."},

    # ── القوالب ──────────────────────────────────────────────────────────
    "prompt_eyebrow":       {"ar": "الصياغة", "en": "Authoring"},
    "prompt_sub":           {"ar": "قوالب التوجيه (Prompts) ومتغيّراتها",
                             "en": "Prompt templates and their variables"},
    "create_prompt":        {"ar": "إنشاء قالب جديد", "en": "Create new template"},
    "prompt_name":          {"ar": "اسم القالب", "en": "Template name"},
    "prompt_content":       {"ar": "المحتوى — استخدم {{variable}} للمتغيرات",
                             "en": "Content — use {{variable}} for variables"},
    "prompt_placeholder":   {"ar": "أجب عن السؤال التالي:\n{{question}}",
                             "en": "Answer the following question:\n{{question}}"},
    "commit_message":       {"ar": "رسالة الالتزام", "en": "Commit message"},
    "first_version":        {"ar": "النسخة الأولى", "en": "First version"},
    "no_prompts":           {"ar": "لا توجد قوالب.", "en": "No templates."},
    "version_badge":        {"ar": "نسخة {v}", "en": "v{v}"},
    "variables":            {"ar": "المتغيرات", "en": "Variables"},
    "view_content":         {"ar": "عرض المحتوى", "en": "View content"},

    # ── النماذج ──────────────────────────────────────────────────────────
    "model_eyebrow":        {"ar": "النماذج", "en": "Models"},
    "model_sub":            {"ar": "عرّف مزوّدي النماذج المستخدمة في التقييم",
                             "en": "Define the model providers used in evaluation"},
    "add_model":            {"ar": "إضافة إعداد نموذج", "en": "Add model config"},
    "config_name":          {"ar": "اسم الإعداد", "en": "Config name"},
    "provider":             {"ar": "المزوّد", "en": "Provider"},
    "model_name_label":     {"ar": "اسم النموذج", "en": "Model name"},
    "seed_label":           {"ar": "Seed (اختياري، -1 = بدون)", "en": "Seed (optional, -1 = none)"},
    "no_models":            {"ar": "لا توجد إعدادات نماذج.", "en": "No model configs."},
    "model_label":          {"ar": "النموذج", "en": "Model"},

    # ── قوالب التقييم ────────────────────────────────────────────────────
    "tpl_eyebrow":          {"ar": "القياس", "en": "Measurement"},
    "tpl_sub":              {"ar": "عرّف مجموعات المقاييس المستخدمة في كل تشغيل",
                             "en": "Define the metric sets used in each run"},
    "tpl_caption":          {"ar": "كل قالب يحتوي قائمة مقاييس. مثال:",
                             "en": "Each template holds a list of metrics. Example:"},
    "create_tpl":           {"ar": "إنشاء قالب تقييم", "en": "Create eval template"},
    "metrics_json":         {"ar": "إعدادات المقاييس (JSON)", "en": "Metric configs (JSON)"},
    "invalid_json":         {"ar": "JSON غير صالح", "en": "Invalid JSON"},
    "no_templates":         {"ar": "لا توجد قوالب تقييم.", "en": "No eval templates."},
    "metrics":              {"ar": "المقاييس", "en": "Metrics"},

    # ── التقييمات ────────────────────────────────────────────────────────
    "run_eyebrow":          {"ar": "التشغيل", "en": "Execution"},
    "run_sub":              {"ar": "أطلق عمليات التقييم وتابع نتائجها",
                             "en": "Launch evaluations and track results"},
    "run_new":              {"ar": "تشغيل تقييم جديد", "en": "Run new evaluation"},
    "create_first":         {"ar": "أنشئ أولًا: ", "en": "Create first: "},
    "need_dataset":         {"ar": "مجموعة بيانات", "en": "a dataset"},
    "need_prompt":          {"ar": "قالب", "en": "a template"},
    "need_model":           {"ar": "نموذج", "en": "a model"},
    "need_tpl":             {"ar": "قالب تقييم", "en": "an eval template"},
    "sel_dataset":          {"ar": "مجموعة البيانات", "en": "Dataset"},
    "sel_prompt":           {"ar": "القالب", "en": "Template"},
    "sel_model":            {"ar": "النموذج", "en": "Model"},
    "sel_tpl":              {"ar": "قالب التقييم", "en": "Eval template"},
    "max_rows_all":         {"ar": "الحد الأقصى للصفوف (0 = الكل)", "en": "Max rows (0 = all)"},
    "run_btn":              {"ar": "تشغيل التقييم", "en": "Run evaluation"},
    "run_started":          {"ar": "بدأ التقييم", "en": "Evaluation started"},
    "no_runs":              {"ar": "لا توجد عمليات تقييم بعد.", "en": "No evaluations yet."},
    "refresh_status":       {"ar": "تحديث الحالة", "en": "Refresh status"},
    "run_title":            {"ar": "تقييم", "en": "Evaluation"},
    "a_run":                {"ar": "تقييم", "en": "Evaluation"},
    "configuration":        {"ar": "إعداد", "en": "Configuration"},
    "processed":            {"ar": "المعالَج", "en": "Processed"},
    "failed":               {"ar": "فشل", "en": "Failed"},
    "run_analytics_exp":    {"ar": "النتائج والتحليلات", "en": "Results & analytics"},
    "m_cost":               {"ar": "التكلفة", "en": "Cost"},
    "m_mean_latency":       {"ar": "متوسط الكمون", "en": "Mean latency"},
    "m_error_rate":         {"ar": "نسبة الأخطاء", "en": "Error rate"},
    "metric_mean_caption":  {"ar": "متوسط كل مقياس", "en": "Mean per metric"},
    "download_reports":     {"ar": "تنزيل التقارير", "en": "Download reports"},
    "download_finetune":    {"ar": "تصدير حلقة الضبط الدقيق", "en": "Fine-tuning exports"},
    "ft_sft":               {"ar": "بيانات SFT", "en": "SFT dataset"},
    "ft_pref":              {"ar": "بيانات تفضيل (DPO)", "en": "Preference (DPO)"},
    "traces_exp":           {"ar": "التتبّع (latency/tokens لكل صف)", "en": "Traces (per-row latency/tokens)"},
    "traces_none":          {"ar": "لا توجد بيانات تتبّع.", "en": "No trace data."},
    "prepare_x":            {"ar": "تجهيز {label}", "en": "Prepare {label}"},
    "download_x":           {"ar": "تنزيل {label}", "en": "Download {label}"},
    "plots":                {"ar": "الرسوم", "en": "Charts"},

    # ── المقارنة ─────────────────────────────────────────────────────────
    "cmp_eyebrow":          {"ar": "التحليل", "en": "Analysis"},
    "cmp_sub":              {"ar": "قارن أداء عدة تشغيلات جنبًا إلى جنب",
                             "en": "Compare multiple runs side by side"},
    "need_two_runs":        {"ar": "تحتاج تشغيلين مكتملين على الأقل للمقارنة.",
                             "en": "You need at least two completed runs to compare."},
    "choose_runs":          {"ar": "اختر تشغيلات للمقارنة", "en": "Select runs to compare"},
    "choose_two":           {"ar": "اختر تشغيلين على الأقل.", "en": "Select at least two runs."},
    "no_compare_results":   {"ar": "لا توجد نتائج للمقارنة.", "en": "No comparison results."},
    "compare_of":           {"ar": "مقارنة {col}", "en": "Comparison of {col}"},
    "cmp_table":            {"ar": "جدول المقارنة", "en": "Comparison table"},
    "rec_best_config":      {"ar": "🏆 التوصية: أفضل إعداد", "en": "🏆 Recommendation: best config"},
    "rec_weights_hint":     {"ar": "اضبط أهمية كل بُعد — الجودة مقابل التكلفة مقابل السرعة.",
                             "en": "Tune how much each dimension matters — quality vs cost vs latency."},
    "rec_w_quality":        {"ar": "وزن الجودة", "en": "Quality weight"},
    "rec_w_cost":           {"ar": "وزن التكلفة", "en": "Cost weight"},
    "rec_w_latency":        {"ar": "وزن السرعة", "en": "Latency weight"},
    "rec_overall":          {"ar": "النتيجة الكلية {score}", "en": "overall {score}"},
    "rec_quality":          {"ar": "الجودة", "en": "quality"},
    "rec_quality_used":     {"ar": "قرّرت الفائز مقاييس موثوقة: {metrics}",
                             "en": "Winner decided by trusted metrics: {metrics}"},
    "rec_report_only":      {"ar": "مقاييس للعرض فقط (judge غير معاير، لم تُستخدم): {metrics}",
                             "en": "Report-only (uncalibrated judge, not used): {metrics}"},

    # ── بوّابة الانحدار ──────────────────────────────────────────────────
    "reg_eyebrow":          {"ar": "الجودة", "en": "Quality"},
    "reg_sub":              {"ar": "هل يتدهور تشغيل جديد مقارنةً بأساس مرجعي؟",
                             "en": "Does a new run regress vs a baseline?"},
    "reg_candidate":        {"ar": "التشغيل المرشّح", "en": "Candidate run"},
    "reg_baseline":         {"ar": "التشغيل الأساس", "en": "Baseline run"},
    "reg_epsilon":          {"ar": "سماحية المقاييس الحتمية", "en": "Deterministic tolerance"},
    "reg_judge_epsilon":    {"ar": "سماحية مقاييس الحَكَم", "en": "Judge tolerance"},
    "reg_run_check":        {"ar": "افحص الانحدار", "en": "Check regression"},
    "reg_same_run":         {"ar": "اختر تشغيلين مختلفين.", "en": "Pick two different runs."},
    "reg_no_baseline":      {"ar": "لا يوجد أساس مرجعي.", "en": "No baseline set."},
    "reg_dataset_mismatch": {"ar": "لا يمكن المقارنة: التشغيلان على بياناتٍ مختلفة (يجب نفس الـ dataset).",
                             "en": "Can't compare: runs use different datasets (must be the same dataset)."},
    "reg_pass":             {"ar": "لا يوجد انحدار.", "en": "No regression."},
    "reg_fail":             {"ar": "تم رصد انحدار.", "en": "Regression detected."},
    "reg_report_only":      {"ar": "هبوط في مقاييس غير موثوقة (للعرض فقط): {metrics}",
                             "en": "Drops in untrusted (report-only) metrics: {metrics}"},

    # ── المعايرة ─────────────────────────────────────────────────────────
    "cal_eyebrow":          {"ar": "الجودة", "en": "Quality"},
    "cal_sub":              {"ar": "قياس اتفاق حَكَم النموذج مع التسميات البشرية",
                             "en": "Measure judge agreement with human labels"},
    "cal_caption":          {"ar": "يقيس Cohen's κ والارتباط على مجموعة golden المدمجة.",
                             "en": "Measures Cohen's κ and correlation on the bundled golden set."},
    "tolerance":            {"ar": "التسامح (tolerance)", "en": "Tolerance"},
    "run_calibration_btn":  {"ar": "تشغيل المعايرة", "en": "Run calibration"},
    "calibrating":          {"ar": "يشغّل الحَكَم على العيّنات (قد يستغرق وقتًا)...",
                             "en": "Running the judge on samples (may take a while)..."},
    "cal_no_items":         {"ar": "لم تُقيَّم أي عناصر — قد يكون الحَكَم المجاني مقيّدًا (rate-limited).",
                             "en": "No items evaluated — the free judge may be rate-limited."},
    "cal_n":                {"ar": "عدد العناصر", "en": "Items"},
    "cal_verdict":          {"ar": "الحكم", "en": "Verdict"},

    # ── مجموعات البيانات (إضافات) ────────────────────────────────────────
    "ds_tab_empty":   {"ar": "إنشاء فارغة", "en": "Create empty"},
    "ds_tab_synth":   {"ar": "توليد اصطناعي", "en": "Synthetic"},
    "ds_tab_docs":    {"ar": "من مستندات", "en": "From documents"},
    "ds_tab_json":    {"ar": "رفع JSON", "en": "Upload JSON"},
    "ds_tab_hf":      {"ar": "استيراد HuggingFace", "en": "HuggingFace"},
    "synth_domain":   {"ar": "المجال / الموضوع", "en": "Domain / topic"},
    "synth_count":    {"ar": "عدد الأسئلة", "en": "Number of questions"},
    "synth_difficulty": {"ar": "الصعوبة", "en": "Difficulty"},
    "gen_model":      {"ar": "نموذج التوليد", "en": "Generator model"},
    "synth_instructions": {"ar": "تعليمات إضافية (اختياري)", "en": "Extra instructions (optional)"},
    "generate_btn":   {"ar": "توليد", "en": "Generate"},
    "gen_started":    {"ar": "بدأ التوليد (قد يستغرق وقتًا)…", "en": "Generation started (may take a while)…"},
    "docs_upload":    {"ar": "ارفع ملفات PDF / TXT", "en": "Upload PDF / TXT files"},
    "questions_per_doc": {"ar": "أسئلة لكل مستند", "en": "Questions per document"},
    "gen_from_docs_btn": {"ar": "توليد من المستندات", "en": "Generate from documents"},
    "json_upload":    {"ar": "ارفع ملف JSON (صفوف)", "en": "Upload JSON file (rows)"},
    "upload_btn":     {"ar": "رفع", "en": "Upload"},
    "ds_name_gen":    {"ar": "اسم المجموعة الناتجة", "en": "Output dataset name"},
    "preview_rows":   {"ar": "معاينة الصفوف", "en": "Preview rows"},
    "no_rows":        {"ar": "لا توجد صفوف.", "en": "No rows."},

    # ── RAG Comparison ───────────────────────────────────────────────────
    "nav_rag":        {"ar": "مقارنة RAG", "en": "RAG Comparison"},
    "rag_eyebrow":    {"ar": "الاسترجاع المُعزّز", "en": "Retrieval-Augmented"},
    "rag_sub":        {"ar": "قارن إعدادات RAG واعثر على الأفضل", "en": "Compare RAG configs and find the best"},
    "rag_step_coll":  {"ar": "1 · مجموعة المستندات", "en": "1 · Document collection"},
    "rag_step_launch": {"ar": "2 · تشغيل المقارنة", "en": "2 · Launch comparison"},
    "rag_step_rank":  {"ar": "3 · الترتيب وأفضل إعداد", "en": "3 · Ranking & best config"},
    "collection_name": {"ar": "اسم المجموعة", "en": "Collection name"},
    "create_collection": {"ar": "إنشاء مجموعة", "en": "Create collection"},
    "coll_created":   {"ar": "تم إنشاء المجموعة", "en": "Collection created"},
    "select_collection": {"ar": "المجموعة", "en": "Collection"},
    "upload_docs":    {"ar": "ارفع مستندات (PDF / TXT) للمجموعة", "en": "Upload documents (PDF / TXT)"},
    "docs_uploaded":  {"ar": "رُفعت المستندات", "en": "Documents uploaded"},
    "no_collections": {"ar": "لا توجد مجموعات — أنشئ واحدة.", "en": "No collections — create one."},
    "documents_count": {"ar": "المستندات", "en": "Documents"},
    "chunk_sizes":    {"ar": "أحجام التقطيع (chunk sizes)", "en": "Chunk sizes"},
    "chunk_overlaps": {"ar": "التداخل (overlaps)", "en": "Chunk overlaps"},
    "top_ks":         {"ar": "Top-K", "en": "Top-K"},
    "embedding_models": {"ar": "نماذج التضمين", "en": "Embedding models"},
    "experiment_name": {"ar": "اسم التجربة", "en": "Experiment name"},
    "rag_run_count": {"ar": "سيتم تشغيل {n} تجربة (حسب المصفوفة المختارة)",
                       "en": "This will launch {n} run(s) (from the selected matrix)"},
    "launch_rag_btn": {"ar": "تشغيل مقارنة RAG", "en": "Launch RAG comparison"},
    "rag_launched":   {"ar": "بدأت المقارنة — التشغيلات قيد التنفيذ", "en": "Comparison launched — runs in progress"},
    "rank_btn":       {"ar": "ترتيب الإعدادات", "en": "Rank configs"},
    "best_config":    {"ar": "أفضل إعداد", "en": "Best config"},
    "composite_score": {"ar": "الدرجة المركّبة", "en": "Composite score"},
    "no_rag_runs":    {"ar": "لا توجد تشغيلات RAG بعد. شغّل مقارنة أولًا.", "en": "No RAG runs yet. Launch a comparison first."},
    "rag_progress":   {"ar": "تقدّم التشغيلات", "en": "Runs progress"},

    # ── مقاييس قالب التقييم ───────────────────────────────────────────────
    "select_metrics": {"ar": "اختر المقاييس", "en": "Select metrics"},
    "tpl_auto_metrics": {"ar": "✨ تم اختيار مقاييس مناسبة لنوع المهمة تلقائياً — أضيفي أو احذفي أيّها بحرّية.",
                          "en": "✨ Metrics recommended for this task type are pre-selected — add or remove any freely."},

    # ── صفحة التشغيل (إضافات) ─────────────────────────────────────────────
    "auto_refresh":   {"ar": "تحديث تلقائي للتقدّم", "en": "Auto-refresh progress"},
    "identifiers":    {"ar": "المعرّفات", "en": "Identifiers"},

    # ── التوصيات ─────────────────────────────────────────────────────────
    "nav_recommendations": {"ar": "التوصيات", "en": "Recommendations"},
    "rec_eyebrow":    {"ar": "التحسين", "en": "Improvement"},
    "rec_sub":        {"ar": "اقتراحات لتحسين القالب بناءً على نتائج التقييم", "en": "Prompt improvement suggestions from eval results"},
    "select_run":     {"ar": "اختر تشغيلًا مكتملًا", "en": "Select a completed run"},
    "no_suggestions": {"ar": "لا توجد توصيات — كل المقاييس فوق العتبة. عمل ممتاز!", "en": "No suggestions — all metrics above threshold. Great job!"},
    "severity":       {"ar": "الخطورة", "en": "Severity"},
    "current_score":  {"ar": "الدرجة الحالية", "en": "Current score"},
    "failure_rate":   {"ar": "نسبة الفشل", "en": "Failure rate"},

    # ── حالات التشغيل ────────────────────────────────────────────────────
    "st_completed":         {"ar": "مكتمل", "en": "Completed"},
    "st_processing":        {"ar": "قيد المعالجة", "en": "Processing"},
    "st_pending":           {"ar": "بالانتظار", "en": "Pending"},
    "st_failed":            {"ar": "فشل", "en": "Failed"},
    "st_cancelled":         {"ar": "ملغى", "en": "Cancelled"},
}
