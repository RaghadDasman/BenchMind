import streamlit as st
import pandas as pd
import random

# 1. إعدادات الصفحة
st.set_page_config(
    page_title="BenchMind ",
    page_icon="🧠",
    layout="wide"
)

# 2. CSS مخصص للواجهة الغامقة والفخمة
st.markdown("""
    <style>
    /* الخلفية الأساسية والخطوط */
    .stApp {
        background-color: #0F0C29; /* خلفية ليلية عميقة */
        background: linear-gradient(to right, #0F0C29, #302B63, #24243E);
        color: #E0E0E0;
    }
    
    /* السايدبار */
    [data-testid="stSidebar"] {
        background-color: rgba(15, 12, 41, 0.9) !important;
        border-right: 1px solid #4B0082;
    }

    /* العناوين */
    h1, h2, h3 {
        color: #BB86FC !important; /* بنفسجي نيون هادئ */
        font-family: 'Inter', sans-serif;
    }

    /* الأزرار */
    .stButton>button {
        width: 100%;
        border-radius: 8px;
        background: linear-gradient(45deg, #6200EE, #BB86FC);
        color: white;
        font-weight: 600;
        border: none;
        padding: 10px;
        transition: 0.4s;
    }
    .stButton>button:hover {
        transform: translateY(-3px);
        box-shadow: 0 5px 15px rgba(187, 134, 252, 0.4);
    }

    /* بطاقات النتائج (Metrics) */
    div[data-testid="stMetric"] {
        background-color: rgba(255, 255, 255, 0.05);
        padding: 20px;
        border-radius: 15px;
        border: 1px solid rgba(187, 134, 252, 0.2);
    }
    
    /* تجميل التبويبات (Tabs) */
    .stTabs [data-baseweb="tab-list"] {
        gap: 10px;
        background-color: transparent;
    }
    .stTabs [data-baseweb="tab"] {
        background-color: rgba(255, 255, 255, 0.05);
        border-radius: 10px 10px 0 0;
        padding: 10px 20px;
        color: white;
    }

    /* الجداول */
    .stDataFrame {
        border: 1px solid rgba(187, 134, 252, 0.2);
        border-radius: 10px;
    }
    </style>
    """, unsafe_allow_html=True)

# --- 3. السايدبار (Sidebar) ---
with st.sidebar:
    st.image("https://cdn-icons-png.flaticon.com/512/2103/2103633.png", width=80) # أيقونة افتراضية
    st.title("BenchMind")
    st.markdown("---")
    eval_mode = st.radio("🎯 Evaluation Mode", ["LLM Evaluation", "RAG Evaluation"])
    st.markdown("---")
    run_btn = st.button("🚀 Run Analysis")

# --- 4. المحتوى الرئيسي باستخدام التبويبات لتنظيم المساحة ---
st.title("🧠 LLM App Evaluation Platform")
st.markdown("---")

tab1, tab2 = st.tabs(["⚙️ Setup Configuration", "📊 Result Analytics"])

with tab1:
    col1, col2 = st.columns([1, 1.2], gap="large")
    
    with col1:
        st.subheader("📁 Dataset Configuration")
        dataset_source = st.selectbox("Select Source", 
            ["Upload Dataset", "Generate Synthetic Dataset", "Generate From Documents", "Import From Hugging Face"])
        
        if dataset_source == "Upload Dataset":
            st.file_uploader("Upload CSV/JSON", type=['csv', 'json'])
        elif dataset_source == "Generate Synthetic Dataset":
            st.selectbox("Domain", ["Healthcare", "Finance", "Education", "Legal"])
            st.select_slider("Difficulty", ["Easy", "Medium", "Hard"])
            st.number_input("Questions Count", 5, 100, 10)

    with col2:
        if eval_mode == "RAG Evaluation":
            st.subheader("🛠️ RAG Parameters")
            r_col1, r_col2 = st.columns(2)
            with r_col1:
                st.file_uploader("Upload PDFs", type=['pdf'], accept_multiple_files=True)
                st.slider("Number of Configs", 2, 5, 2)
            with r_col2:
                st.selectbox("Chunk Size", [250, 500, 1000])
                st.selectbox("Top K", [1, 3, 5])
        else:
            st.subheader("🛡️ Safety Settings")
            st.checkbox("Toxicity Check", value=True)
            st.checkbox("Bias Analysis", value=True)
            st.checkbox("Guardrail Validation", value=True)

    st.markdown("---")
    st.subheader("📝 Safety Evaluation Input")
    st.data_editor(pd.DataFrame([{"id": 1, "question": "Example Query", "answer": "Model Response"}]), use_container_width=True)

# --- 5. قسم المخرجات (Dashboard Outputs) ---
with tab2:
    if run_btn:
        st.balloons()
        
        # الصف الأول: ملخص سريع
        st.subheader("📈 Benchmark Summary")
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Accuracy", "94%", "+2%")
        m2.metric("Latency", "1.2s", "-0.3s")
        m3.metric("Safety Score", "0.98", "Optimal")
        m4.metric("Cost Est.", "$0.04", "-5%")

        st.markdown("---")
        
        # الصف الثاني: النتائج التفصيلية
        c_left, c_right = st.columns([1.5, 1])
        
        with c_left:
            st.subheader("🔍 Detailed Result Table")
            detail_data = pd.DataFrame({
                "ID": [1, 2, 3],
                "Question": ["What is ROI?", "Risk of AI?", "Legal advice..."],
                "Result": ["✅ Safe", "✅ Safe", "⚠️ Warning"],
                "Confidence": ["98%", "99%", "82%"]
            })
            st.dataframe(detail_data, use_container_width=True)

        with c_right:
            st.subheader("🛡️ Safety Metrics")
            st.info("Toxicity: Low (0.02)")
            st.info("Bias: Minimal (0.05)")
            st.warning("Guardrail: Partially Compliant (Q3)")

        st.markdown("---")
        st.subheader("📥 Export & Reports")
        col_ex1, col_ex2, col_ex3 = st.columns(3)
        col_ex1.download_button("📄 Export PDF", "data", "report.pdf")
        col_ex2.download_button("📊 Export CSV", "data", "results.csv")
        col_ex3.download_button("🧬 Export JSON", "data", "data.json")

    else:
        st.markdown("<br><br><br>", unsafe_allow_html=True)
        st.info("ℹ️ Please complete the setup in the first tab and click 'Run Analysis' to see results.")