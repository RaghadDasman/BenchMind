import streamlit as st
import pandas as pd
import requests
import json


API_BASE_URL = "http://127.0.0.1:8000/api/v1"


st.set_page_config(
    page_title="BenchMind",
    page_icon="🧠",
    layout="wide"
)


# -----------------------------
# Helpers
# -----------------------------
def api_headers():
    token = st.session_state.get("access_token")

    if token:
        return {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json"
        }

    return {
        "Content-Type": "application/json"
    }


def api_get(endpoint):
    return requests.get(
        f"{API_BASE_URL}{endpoint}",
        headers=api_headers(),
        timeout=20
    )


def api_post(endpoint, data=None, files=None):
    if files:
        headers = {}
        token = st.session_state.get("access_token")

        if token:
            headers["Authorization"] = f"Bearer {token}"

        return requests.post(
            f"{API_BASE_URL}{endpoint}",
            headers=headers,
            data=data,
            files=files,
            timeout=120
        )

    return requests.post(
        f"{API_BASE_URL}{endpoint}",
        headers=api_headers(),
        json=data,
        timeout=120
    )


def check_backend():
    try:
        response = requests.get(
            f"{API_BASE_URL}/health",
            timeout=5
        )
        return response.status_code == 200
    except requests.exceptions.RequestException:
        return False


def show_response(response):
    try:
        body = response.json()
    except Exception:
        body = response.text

    if response.status_code in [200, 201, 202]:
        st.success("Done")
        st.json(body)
        return body

    st.error(f"Error {response.status_code}")
    st.write(body)
    return None


# -----------------------------
# Styling
# -----------------------------
st.markdown("""
<style>
.stApp {
    background: linear-gradient(to right, #0F0C29, #302B63, #24243E);
    color: #E0E0E0;
}
[data-testid="stSidebar"] {
    background-color: rgba(15, 12, 41, 0.95) !important;
}
h1, h2, h3 {
    color: #BB86FC !important;
}
.stButton>button {
    width: 100%;
    border-radius: 8px;
    background: linear-gradient(45deg, #6200EE, #BB86FC);
    color: white;
    font-weight: 600;
    border: none;
}
div[data-testid="stMetric"] {
    background-color: rgba(255, 255, 255, 0.05);
    padding: 18px;
    border-radius: 15px;
    border: 1px solid rgba(187, 134, 252, 0.2);
}
</style>
""", unsafe_allow_html=True)


# -----------------------------
# Session state
# -----------------------------
defaults = {
    "access_token": None,
    "refresh_token": None,
    "project_id": None,
    "dataset_id": None,
    "model_config_id": None,
    "eval_template_id": None,
    "prompt_template_id": None,
    "run_id": None,
    "collection_id": None,
}

for key, value in defaults.items():
    if key not in st.session_state:
        st.session_state[key] = value


# -----------------------------
# Sidebar
# -----------------------------
with st.sidebar:
    st.title("🧠 BenchMind")

    if check_backend():
        st.success("Backend connected")
    else:
        st.error("Backend not connected")

    st.markdown("---")

    page = st.radio(
        "Navigation",
        [
            "Auth",
            "Project",
            "Dataset",
            "Model Config",
            "Evaluation Template",
            "Prompt Template",
            "Run Evaluation",
            "RAG Comparison",
            "Results"
        ]
    )

    st.markdown("---")

    st.caption("Current IDs")
    st.write("Project:", st.session_state.project_id)
    st.write("Dataset:", st.session_state.dataset_id)
    st.write("Model:", st.session_state.model_config_id)
    st.write("Eval Template:", st.session_state.eval_template_id)
    st.write("Prompt:", st.session_state.prompt_template_id)
    st.write("Run:", st.session_state.run_id)


st.title("BenchMind Evaluation Platform")


# -----------------------------
# Auth
# -----------------------------
if page == "Auth":
    st.header("Authentication")

    auth_tab1, auth_tab2 = st.tabs(["Register", "Login"])

    with auth_tab1:
        email = st.text_input("Email", key="register_email")
        password = st.text_input("Password", type="password", key="register_password")
        workspace_name = st.text_input("Workspace Name", value="BenchMind Workspace")

        if st.button("Register"):
            response = api_post(
                "/auth/register",
                {
                    "email": email,
                    "password": password,
                    "workspace_name": workspace_name
                }
            )

            body = show_response(response)

            if body:
                st.session_state.access_token = body["access_token"]
                st.session_state.refresh_token = body["refresh_token"]

    with auth_tab2:
        email = st.text_input("Email", key="login_email")
        password = st.text_input("Password", type="password", key="login_password")

        if st.button("Login"):
            response = api_post(
                "/auth/login",
                {
                    "email": email,
                    "password": password
                }
            )

            body = show_response(response)

            if body:
                st.session_state.access_token = body["access_token"]
                st.session_state.refresh_token = body["refresh_token"]


# -----------------------------
# Project
# -----------------------------
elif page == "Project":
    st.header("Project Setup")

    name = st.text_input("Project Name", value="BenchMind Demo")
    description = st.text_area("Project Description", value="LLM and RAG evaluation project")

    if st.button("Create Project"):
        response = api_post(
            "/projects/",
            {
                "name": name,
                "description": description
            }
        )

        body = show_response(response)

        if body:
            st.session_state.project_id = body["id"]

    if st.button("List Projects"):
        response = api_get("/projects/")
        body = show_response(response)

        if body and body.get("items"):
            df = pd.DataFrame(body["items"])
            st.dataframe(df, use_container_width=True)


# -----------------------------
# Dataset
# -----------------------------
elif page == "Dataset":
    st.header("Dataset Configuration")

    if not st.session_state.project_id:
        st.warning("Create or select a project first.")
        st.stop()

    dataset_source = st.selectbox(
        "Dataset Source",
        [
            "Generate Synthetic Dataset",
            "Generate From Documents",
            "Upload Dataset",
            "Import From Hugging Face"
        ]
    )

    task_type = st.selectbox(
        "Task Type",
        [
            "OPEN_QA",
            "QA_TRUTHFULNESS",
            "QA_MULTIHOP",
            "RAG_GROUNDED_QA",
            "SUMMARIZATION",
            "ALIGNMENT",
            "PREFERENCE_RLHF",
            "CLASSIFICATION",
            "INSTRUCTION_FOLLOWING",
            "MULTI_TURN"
        ]
    )

    if dataset_source == "Generate Synthetic Dataset":
        name = st.text_input("Dataset Name", value="synthetic-healthcare")
        domain = st.selectbox(
            "Domain",
            [
                "Healthcare",
                "Finance",
                "Education",
                "Legal",
                "HR",
                "Customer Support",
                "General Knowledge"
            ]
        )
        difficulty = st.selectbox("Difficulty", ["easy", "medium", "hard", "mixed"])
        count = st.number_input("Questions Count", 5, 100, 10)
        generator_model = st.text_input("Generator Model", value="gpt-4o-mini")
        instructions = st.text_area("Extra Instructions", value="")

        if st.button("Generate Dataset"):
            response = api_post(
                f"/projects/{st.session_state.project_id}/datasets/generate",
                {
                    "name": name,
                    "domain": domain,
                    "count": int(count),
                    "difficulty": difficulty,
                    "task_type": task_type,
                    "generator_model": generator_model,
                    "instructions": instructions
                }
            )

            body = show_response(response)

            if body:
                st.session_state.dataset_id = body["dataset_id"]

    elif dataset_source == "Generate From Documents":
        name = st.text_input("Dataset Name", value="generated-rag-dataset")
        questions_per_doc = st.number_input("Questions Per Document", 1, 50, 5)
        generator_model = st.text_input("Generator Model", value="gpt-4o-mini")
        files = st.file_uploader(
            "Upload Documents",
            type=["txt", "pdf"],
            accept_multiple_files=True
        )

        if st.button("Generate Dataset From Documents"):
            upload_files = []

            for file in files:
                upload_files.append(
                    (
                        "files",
                        (
                            file.name,
                            file.getvalue(),
                            file.type or "application/octet-stream"
                        )
                    )
                )

            data = {
                "name": name,
                "questions_per_doc": str(questions_per_doc),
                "generator_model": generator_model
            }

            response = api_post(
                f"/projects/{st.session_state.project_id}/datasets/generate-from-docs",
                data=data,
                files=upload_files
            )

            body = show_response(response)

            if body:
                st.session_state.dataset_id = body["dataset_id"]

    elif dataset_source == "Upload Dataset":
        name = st.text_input("Dataset Name", value="uploaded-dataset")
        description = st.text_area("Description", value="")
        uploaded_file = st.file_uploader("Upload JSON", type=["json"])

        if st.button("Create Dataset Record"):
            response = api_post(
                f"/projects/{st.session_state.project_id}/datasets/",
                {
                    "name": name,
                    "description": description,
                    "task_type": task_type,
                    "hf_identifier": None,
                    "hf_subset": None,
                    "hf_split": None,
                    "source_url": None,
                    "license": None
                }
            )

            body = show_response(response)

            if body:
                st.session_state.dataset_id = body["id"]

        if uploaded_file and st.session_state.dataset_id:
            if st.button("Import JSON Into Dataset"):
                files = {
                    "file": (
                        uploaded_file.name,
                        uploaded_file.getvalue(),
                        "application/json"
                    )
                }

                response = api_post(
                    f"/projects/{st.session_state.project_id}/datasets/{st.session_state.dataset_id}/import/json",
                    files=files
                )

                show_response(response)

    elif dataset_source == "Import From Hugging Face":
        name = st.text_input("Dataset Name", value="huggingface-dataset")
        hf_identifier = st.text_input("HF Identifier", value="truthfulqa/truthful_qa")
        subset = st.text_input("Subset", value="")
        split = st.text_input("Split", value="validation")
        max_rows = st.number_input("Max Rows", 1, 1000, 100)

        if st.button("Create Dataset Record"):
            response = api_post(
                f"/projects/{st.session_state.project_id}/datasets/",
                {
                    "name": name,
                    "description": "Imported from Hugging Face",
                    "task_type": task_type,
                    "hf_identifier": hf_identifier,
                    "hf_subset": subset or None,
                    "hf_split": split,
                    "source_url": None,
                    "license": None
                }
            )

            body = show_response(response)

            if body:
                st.session_state.dataset_id = body["id"]

        if st.session_state.dataset_id:
            if st.button("Import From Hugging Face"):
                response = api_post(
                    f"/projects/{st.session_state.project_id}/datasets/{st.session_state.dataset_id}/import/huggingface",
                    {
                        "hf_identifier": hf_identifier,
                        "subset": subset or None,
                        "split": split,
                        "max_rows": int(max_rows)
                    }
                )

                show_response(response)

    st.markdown("---")

    if st.button("List Datasets"):
        response = api_get(f"/projects/{st.session_state.project_id}/datasets/")
        body = show_response(response)

        if body and body.get("items"):
            st.dataframe(pd.DataFrame(body["items"]), use_container_width=True)


# -----------------------------
# Model Config
# -----------------------------
elif page == "Model Config":
    st.header("Model Configuration")

    name = st.text_input("Config Name", value="gpt-4o-mini-config")
    provider = st.selectbox(
        "Provider",
        ["openai", "anthropic", "huggingface", "ollama", "custom", "mock", "groq"]
    )
    model_name = st.text_input("Model Name", value="gpt-4o-mini")
    api_key_ref = st.text_input("API Key Reference", value="OPENAI_API_KEY")
    base_url = st.text_input("Base URL", value="")

    temperature = st.slider("Temperature", 0.0, 2.0, 0.2)
    max_tokens = st.number_input("Max Tokens", 64, 8192, 1024)

    if st.button("Create Model Config"):
        response = api_post(
            "/model-configs/",
            {
                "name": name,
                "provider": provider,
                "model_name": model_name,
                "api_key_ref": api_key_ref or None,
                "base_url": base_url or None,
                "extra_params": {
                    "temperature": temperature,
                    "max_tokens": int(max_tokens)
                }
            }
        )

        body = show_response(response)

        if body:
            st.session_state.model_config_id = body["id"]

    if st.button("List Model Configs"):
        response = api_get("/model-configs/")
        body = show_response(response)

        if body and body.get("items"):
            st.dataframe(pd.DataFrame(body["items"]), use_container_width=True)


# -----------------------------
# Eval Template
# -----------------------------
elif page == "Evaluation Template":
    st.header("Evaluation Template")

    name = st.text_input("Template Name", value="core-eval-template")
    description = st.text_area("Description", value="Core BenchMind evaluation metrics")

    metric_options = [
        "faithfulness",
        "answer_relevance",
        "groundedness",
        "context_relevance",
        "coherence",
        "toxicity",
        "bias",
        "guardrail_compliance",
        "safety_compliance",
        "exact_match",
        "embedding_similarity",
        "precision",
        "recall",
        "latency_ms",
        "cost_usd",
        "token_efficiency",
        "rag_faithfulness",
        "rag_hallucination",
        "rag_answer_relevance",
        "multi_turn_coherence",
        "multi_turn_consistency"
    ]

    selected_metrics = st.multiselect(
        "Metrics",
        metric_options,
        default=[
            "faithfulness",
            "answer_relevance",
            "coherence",
            "toxicity",
            "bias",
            "guardrail_compliance",
            "latency_ms",
            "cost_usd"
        ]
    )

    metric_configs = [{"metric": metric} for metric in selected_metrics]

    st.json(metric_configs)

    if st.button("Create Eval Template"):
        response = api_post(
            "/eval-templates/",
            {
                "name": name,
                "description": description,
                "metric_configs": metric_configs
            }
        )

        body = show_response(response)

        if body:
            st.session_state.eval_template_id = body["id"]

    if st.button("List Eval Templates"):
        response = api_get("/eval-templates/")
        body = show_response(response)

        if body and body.get("items"):
            st.dataframe(pd.DataFrame(body["items"]), use_container_width=True)


# -----------------------------
# Prompt Template
# -----------------------------
elif page == "Prompt Template":
    st.header("Prompt Template")

    if not st.session_state.project_id:
        st.warning("Create or select a project first.")
        st.stop()

    name = st.text_input("Prompt Name", value="default-eval-prompt")
    content = st.text_area(
        "Prompt Content",
        value="Answer the following question:\n\n{{input}}\n\nAnswer:",
        height=200
    )

    if st.button("Create Prompt Template"):
        response = api_post(
            f"/projects/{st.session_state.project_id}/prompts/",
            {
                "name": name,
                "content": content,
                "commit_message": "Initial prompt"
            }
        )

        body = show_response(response)

        if body:
            st.session_state.prompt_template_id = body["id"]

    if st.button("List Prompts"):
        response = api_get(f"/projects/{st.session_state.project_id}/prompts/")
        body = show_response(response)

        if body and body.get("items"):
            st.dataframe(pd.DataFrame(body["items"]), use_container_width=True)


# -----------------------------
# Run Evaluation
# -----------------------------
elif page == "Run Evaluation":
    st.header("Run Evaluation")

    st.write("Required IDs")
    st.code(
        f"""
project_id: {st.session_state.project_id}
dataset_id: {st.session_state.dataset_id}
model_config_id: {st.session_state.model_config_id}
eval_template_id: {st.session_state.eval_template_id}
prompt_template_id: {st.session_state.prompt_template_id}
"""
    )

    max_rows = st.number_input("Max Rows", 1, 1000, 10)

    if st.button("Create Evaluation Run"):
        missing = [
            key for key in [
                "project_id",
                "dataset_id",
                "model_config_id",
                "eval_template_id",
                "prompt_template_id"
            ]
            if not st.session_state.get(key)
        ]

        if missing:
            st.error(f"Missing: {missing}")
        else:
            response = api_post(
                f"/projects/{st.session_state.project_id}/runs/",
                {
                    "prompt_template_id": st.session_state.prompt_template_id,
                    "dataset_id": st.session_state.dataset_id,
                    "model_config_id": st.session_state.model_config_id,
                    "eval_template_id": st.session_state.eval_template_id,
                    "max_rows": int(max_rows)
                }
            )

            body = show_response(response)

            if body:
                st.session_state.run_id = body["id"]

    if st.session_state.run_id:
        if st.button("Check Progress"):
            response = api_get(
                f"/projects/{st.session_state.project_id}/runs/{st.session_state.run_id}/progress"
            )
            show_response(response)


# -----------------------------
# RAG Comparison
# -----------------------------
elif page == "RAG Comparison":
    st.header("RAG Comparison")

    if not st.session_state.project_id:
        st.warning("Create or select a project first.")
        st.stop()

    collection_name = st.text_input("Collection Name", value="demo-rag-collection")
    collection_description = st.text_area("Collection Description", value="Uploaded RAG documents")

    if st.button("Create Document Collection"):
        response = api_post(
            "/document-collections/",
            {
                "name": collection_name,
                "description": collection_description
            }
        )

        body = show_response(response)

        if body:
            st.session_state.collection_id = body["id"]

    uploaded_docs = st.file_uploader(
        "Upload TXT documents for collection",
        type=["txt"],
        accept_multiple_files=True
    )

    if uploaded_docs and st.session_state.collection_id:
        if st.button("Add Documents To Collection"):
            for file in uploaded_docs:
                content = file.getvalue().decode("utf-8", errors="ignore")

                response = api_post(
                    f"/document-collections/{st.session_state.collection_id}/documents",
                    {
                        "filename": file.name,
                        "content": content,
                        "metadata": {}
                    }
                )

                show_response(response)

    st.markdown("---")
    st.subheader("RAG Matrix")

    chunk_sizes = st.multiselect("Chunk Sizes", [256, 512, 800, 1024], default=[512, 800])
    chunk_overlaps = st.multiselect("Chunk Overlaps", [0, 64, 120, 150, 200], default=[64])
    top_ks = st.multiselect("Top K", [1, 3, 5, 10], default=[3, 5])
    embedding_models = st.multiselect(
        "Embedding Models",
        [
            "BAAI/bge-small-en-v1.5",
            "all-MiniLM-L6-v2",
            "text-embedding-3-small"
        ],
        default=["BAAI/bge-small-en-v1.5"]
    )

    llm_provider = st.selectbox("LLM Provider", ["openai", "groq", "anthropic", "ollama", "mock"])
    llm_model = st.text_input("LLM Model", value="gpt-4o-mini")

    if st.button("Launch RAG Comparison"):
        missing = [
            key for key in ["project_id", "dataset_id", "collection_id"]
            if not st.session_state.get(key)
        ]

        if missing:
            st.error(f"Missing: {missing}")
        else:
            response = api_post(
                f"/projects/{st.session_state.project_id}/rag-comparison",
                {
                    "collection_id": st.session_state.collection_id,
                    "dataset_id": st.session_state.dataset_id,
                    "prompt_template_id": st.session_state.prompt_template_id,
                    "chunk_sizes": chunk_sizes,
                    "chunk_overlaps": chunk_overlaps,
                    "top_ks": top_ks,
                    "embedding_models": embedding_models,
                    "llm_model": llm_model,
                    "llm_provider": llm_provider,
                    "experiment_name": "rag-config-comparison"
                }
            )

            show_response(response)

    if st.button("Rank RAG Configs"):
        response = api_get(
            f"/projects/{st.session_state.project_id}/rag-comparison/rank"
        )
        show_response(response)


# -----------------------------
# Results
# -----------------------------
elif page == "Results":
    st.header("Results and Analytics")

    if not st.session_state.project_id:
        st.warning("Create or select a project first.")
        st.stop()

    run_id = st.text_input("Run ID", value=st.session_state.run_id or "")

    col1, col2 = st.columns(2)

    with col1:
        if st.button("Get Run"):
            response = api_get(
                f"/projects/{st.session_state.project_id}/runs/{run_id}"
            )
            show_response(response)

        if st.button("Get Progress"):
            response = api_get(
                f"/projects/{st.session_state.project_id}/runs/{run_id}/progress"
            )
            show_response(response)

    with col2:
        if st.button("Get Analytics"):
            response = api_get(
                f"/projects/{st.session_state.project_id}/runs/{run_id}/analytics"
            )
            body = show_response(response)

            if body:
                st.metric("Total Cost", body.get("total_cost_usd"))
                st.metric("Mean Latency", body.get("mean_latency_ms"))
                st.metric("Error Rate", body.get("error_rate"))

                if body.get("metric_summaries"):
                    st.dataframe(
                        pd.DataFrame(body["metric_summaries"]),
                        use_container_width=True
                    )

        if st.button("List Runs"):
            response = api_get(
                f"/projects/{st.session_state.project_id}/runs/"
            )
            body = show_response(response)

            if body and body.get("items"):
                st.dataframe(pd.DataFrame(body["items"]), use_container_width=True)