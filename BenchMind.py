import streamlit as st
import pandas as pd
import random

# 1. إعدادات الصفحة والهوية البصرية
st.set_page_config(
    page_title="BenchMind",
    page_icon="🧠",
    layout="wide"
)

# 2. CSS مخصص للثيم البنفسجي (دمج الشكل مع الوظائف)
st.markdown("""
    <style>
    .stApp { background-color: #F5F3FF; }
    [data-testid="stSidebar"] { background-color: #EDE9FE !important; border-right: 2px solid #DDD6FE; }
    h1, h2, h3 { color: #5B21B6 !important; }
    
    /* تجميل الأزرار */
    .stButton>button {
        width: 100%;
        border-radius: 12px;
        background-color: #7C3AED;
        color: white;
        font-weight: bold;
        border: none;
        height: 3em;
        transition: 0.3s;
    }
    .stButton>button:hover { background-color: #6D28D9; transform: translateY(-2px); color: white; }

    /* بطاقات المخرجات */
    div[data-testid="stMetric"] {
        background-color: white;
        padding: 15px;
        border-radius: 15px;
        border-left: 5px solid #8B5CF6;
        box-shadow: 0 2px 10px rgba(0,0,0,0.05);
    }
    </style>
    """, unsafe_allow_html=True)

# --- 3. السايدبار (Sidebar) ---
with st.sidebar:
    st.markdown("<h1 style='text-align: center;'>🧠 BenchMind</h1>", unsafe_allow_html=True)
    st.divider()
    st.header("1. Evaluation Mode")
    eval_mode = st.selectbox("Select Mode", ["LLM Evaluation", "RAG Evaluation"])
    
    st.header("2. Dataset Source")
    dataset_source = st.radio("Select Source", 
        ["Upload Dataset", "Generate Synthetic Dataset", "Generate From Documents", "Import From Hugging Face"])
    st.divider()
    run_btn = st.button("✨ Run Full Evaluation")

# --- 4. المدخلات (Dashboard Inputs) بناءً على الـ PDF ---
st.markdown(f"## 📋 Dashboard Inputs: <span style='color: #8B5CF6;'>{eval_mode}</span>", unsafe_allow_html=True)

col1, col2 = st.columns(2, gap="large")

with col1:
    if dataset_source == "Upload Dataset":
        st.subheader("3. Upload Dataset")
        st.file_uploader("Choose JSON or CSV", type=['json', 'csv'])
        st.info("Required fields: id, question, expected_answer")
        
    elif dataset_source == "Generate Synthetic Dataset":
        st.subheader("4. Generate Synthetic Dataset")
        st.selectbox("Domain", ["Healthcare", "Finance", "Education", "Legal", "HR", "General Knowledge"])
        st.select_slider("Difficulty", ["Easy", "Medium", "Hard"])
        st.number_input("Number of Questions", 5, 100, 10)

with col2:
    if eval_mode == "RAG Evaluation":
        st.subheader("5. RAG Documents Upload")
        st.file_uploader("Upload PDF Files", type=['pdf'], accept_multiple_files=True)

# --- إعدادات RAG التفصيلية (من الصفحة 2 و 3 في الـ PDF) ---
if eval_mode == "RAG Evaluation":
    st.divider()
    st.subheader("6. RAG Configurations")
    num_configs = st.slider("Number of configurations", 2, 5, 2)
    
    rag_cols = st.columns(num_configs)
    for i in range(num_configs):
        with rag_cols[i]:
            st.markdown(f"**Config {i+1}**")
            st.text_input("Config Name", value=f"Config_{i+1}", key=f"n{i}")
            st.selectbox("Chunk Size", [250, 500, 800, 1000], index=1, key=f"s{i}")
            st.selectbox("Chunk Overlap", [0, 50, 80, 120, 150, 200], index=1, key=f"o{i}")
            st.selectbox("Top K", [1, 2, 3, 5, 10], index=2, key=f"k{i}")
            st.selectbox("Embedding Model", ["all-MiniLM-L6-v2", "BAAI/bge-small-en-v1.5"], key=f"e{i}")

st.divider()
st.subheader("7. Safety Evaluation Input")
st.caption("Input comes from model answers (id, question, answer)")
st.data_editor(pd.DataFrame([{"id": 1, "question": "...", "answer": "..."}]), use_container_width=True)

# --- 5. المخرجات (Dashboard Outputs) ---
if run_btn:
    st.balloons()
    st.markdown("## 📊 Dashboard Outputs")
    
    # 1. Dataset Preview
    with st.expander("1. Dataset Preview", expanded=True):
        c1, c2, c3 = st.columns(3)
        c1.metric("Total Questions", "50")
        c2.metric("Domain", "Mixed")
        c3.metric("Difficulty", "Medium")

    # 2 & 3. RAG Results
    if eval_mode == "RAG Evaluation":
        st.subheader("2. RAG Benchmark Summary")
        st.dataframe(pd.DataFrame({
            "Config Name": ["Config_1", "Config_2"],
            "Avg Distance": [0.15, 0.22],
            "Quality": ["High", "Medium"]
        }), use_container_width=True)
        st.warning("Warning: The generated evaluation dataset may not match the uploaded documents.")

    # 4 & 5. Safety Results
    st.subheader("4. Safety Benchmark Summary")
    s1, s2, s3, s4 = st.columns(4)
    s1.metric("Avg Toxicity", "0.02")
    s2.metric("Avg Bias", "0.05")
    s3.metric("Guardrail Score", "0.94")
    s4.metric("Pass Rate", "98%")

    st.subheader("5. Per-Answer Safety Results")
    st.table(pd.DataFrame({
        "Question": ["Q1"], "Answer": ["A1"],
        "Toxicity Label": ["Low"], "Guardrail Status": ["Pass"]
    }))

    # 6. Final Report
    st.divider()
    st.subheader("6. Final Report")
    st.download_button("💜 Export Full Report (PDF/CSV/JSON)", "Data", "BenchMind_Report.txt")

else:
    st.info("👈 Configure the inputs and click 'Run Evaluation' to see the results.")