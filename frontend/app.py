import time
from typing import Any
import io
from pypdf import PdfReader

import pandas as pd
import requests
import streamlit as st

API_BASE_URL = "http://127.0.0.1:8000/api/v1"

st.set_page_config(page_title="BenchMind", page_icon="🧠", layout="wide")


def api_headers(json_content: bool = True) -> dict[str, str]:
    headers: dict[str, str] = {}
    token = st.session_state.get("access_token")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if json_content:
        headers["Content-Type"] = "application/json"
    return headers


def api_get(endpoint: str, timeout: int = 30) -> requests.Response:
    return requests.get(f"{API_BASE_URL}{endpoint}", headers=api_headers(), timeout=timeout)


def api_post(endpoint: str, data: dict | None = None, files=None, timeout: int = 180) -> requests.Response:
    if files:
        return requests.post(
            f"{API_BASE_URL}{endpoint}",
            headers=api_headers(json_content=False),
            data=data,
            files=files,
            timeout=timeout,
        )
    return requests.post(f"{API_BASE_URL}{endpoint}", headers=api_headers(), json=data, timeout=timeout)


def parse_response(response: requests.Response) -> Any:
    try:
        return response.json()
    except Exception:
        return response.text


def show_response(response):
    try:
        body = response.json()
    except Exception:
        body = response.text

    if response.status_code in [200, 201, 202]:
        st.success("Done")

        if isinstance(body, dict):
            st.json(body)
        else:
            st.write(body)

        return body

    st.error(f"Error {response.status_code}")
    st.write(body)
    return None


def check_backend() -> bool:
    try:
        return api_get("/health", timeout=5).status_code == 200
    except Exception:
        return False


def list_items(endpoint: str) -> list[dict]:
    try:
        response = api_get(endpoint)
        body = parse_response(response)
        if response.status_code not in [200, 201]:
            return []
        if isinstance(body, dict) and isinstance(body.get("items"), list):
            return body["items"]
        if isinstance(body, list):
            return body
        return []
    except Exception:
        return []


def option_label(item: dict, fields: list[str]) -> str:
    parts = []
    for field in fields:
        value = item.get(field)
        if value not in [None, ""]:
            parts.append(str(value))
    parts.append(str(item.get("id", ""))[:8])
    return " | ".join(parts)


def select_from_items(label: str, items: list[dict], state_key: str, label_fields: list[str]) -> str | None:
    if not items:
        st.info(f"No {label.lower()} found.")
        return st.session_state.get(state_key)

    ids = [str(item["id"]) for item in items]
    labels = {str(item["id"]): option_label(item, label_fields) for item in items}
    current = st.session_state.get(state_key)
    index = ids.index(current) if current in ids else 0

    selected = st.selectbox(label, ids, index=index, format_func=lambda item_id: labels.get(item_id, item_id))
    st.session_state[state_key] = selected
    return selected


def safe_df(items: list[dict]) -> None:
    if items:
        st.dataframe(pd.DataFrame(items), use_container_width=True)
    else:
        st.info("No records found.")


def show_dataset_rows(project_id: str | None, dataset_id: str | None, page_size: int = 100) -> None:
    if not project_id or not dataset_id:
        st.info("Select a dataset first.")
        return

    response = api_get(
        f"/projects/{project_id}/datasets/{dataset_id}/rows?page=1&page_size={page_size}",
        timeout=60,
    )
    body = parse_response(response)

    if response.status_code != 200:
        st.error(f"Could not load dataset rows. Status {response.status_code}")
        st.write(body)
        return

    rows = body.get("items", []) if isinstance(body, dict) else []

    if not rows:
        st.warning("No rows found for this dataset.")
        return

    preview_rows = []
    for row in rows:
        preview_rows.append({
            "row_index": row.get("row_index"),
            "input": row.get("input"),
            "expected_output": row.get("expected_output"),
            "context": row.get("context"),
        })

    st.caption(f"Showing {len(preview_rows)} rows")
    st.dataframe(pd.DataFrame(preview_rows), use_container_width=True)


st.markdown(
    """
<style>
.stApp {background: linear-gradient(to right, #0F0C29, #302B63, #24243E); color: #E0E0E0;}
[data-testid="stSidebar"] {background-color: rgba(15, 12, 41, 0.95) !important;}
h1, h2, h3 {color: #BB86FC !important;}
.stButton>button {width: 100%; border-radius: 8px; background: linear-gradient(45deg, #6200EE, #BB86FC); color: white; font-weight: 600; border: none;}
div[data-testid="stMetric"] {background-color: rgba(255,255,255,.05); padding: 18px; border-radius: 15px; border: 1px solid rgba(187,134,252,.2);}
</style>
""",
    unsafe_allow_html=True,
)


for key, value in {
    "access_token": None,
    "refresh_token": None,
    "project_id": None,
    "dataset_id": None,
    "model_config_id": None,
    "eval_template_id": None,
    "prompt_template_id": None,
    "run_id": None,
    "collection_id": None,
    "rag_run_ids": [],
}.items():
    if key not in st.session_state:
        st.session_state[key] = value


with st.sidebar:
    st.title("BenchMind")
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
            "Results",
            "Recommendations",
        ],
    )
    st.markdown("---")
    st.caption("Selected IDs")
    st.write("Project:", st.session_state.project_id)
    st.write("Dataset:", st.session_state.dataset_id)
    st.write("Model:", st.session_state.model_config_id)
    st.write("Eval Template:", st.session_state.eval_template_id)
    st.write("Prompt:", st.session_state.prompt_template_id)
    st.write("Run:", st.session_state.run_id)


st.title("BenchMind Evaluation Platform")


if page == "Auth":
    st.header("Authentication")
    auth_tab1, auth_tab2 = st.tabs(["Register", "Login"])
    with auth_tab1:
        email = st.text_input("Email", key="register_email")
        password = st.text_input("Password", type="password", key="register_password")
        workspace_name = st.text_input("Workspace Name", value="BenchMind Workspace")
        if st.button("Register"):
            body = show_response(api_post("/auth/register", {"email": email, "password": password, "workspace_name": workspace_name}))
            if body:
                st.session_state.access_token = body.get("access_token")
                st.session_state.refresh_token = body.get("refresh_token")
    with auth_tab2:
        email = st.text_input("Email", key="login_email")
        password = st.text_input("Password", type="password", key="login_password")
        if st.button("Login"):
            body = show_response(api_post("/auth/login", {"email": email, "password": password}))
            if body:
                st.session_state.access_token = body.get("access_token")
                st.session_state.refresh_token = body.get("refresh_token")


elif page == "Project":
    st.header("Project Setup")
    with st.expander("Create New Project", expanded=True):
        name = st.text_input("Project Name", value="BenchMind Demo")
        description = st.text_area("Project Description", value="LLM and RAG evaluation project")
        if st.button("Create Project"):
            body = show_response(api_post("/projects/", {"name": name, "description": description}))
            if body:
                st.session_state.project_id = body.get("id")

    st.subheader("Select Existing Project")
    projects = list_items("/projects/")
    select_from_items("Project", projects, "project_id", ["name", "description"])
    safe_df(projects)


elif page == "Dataset":
    st.header("Dataset Configuration")
    if not st.session_state.project_id:
        st.warning("Create or select a project first.")
        st.stop()

    st.subheader("Existing Datasets")
    datasets = list_items(f"/projects/{st.session_state.project_id}/datasets/")
    select_from_items("Dataset", datasets, "dataset_id", ["name", "task_type", "description"])
    safe_df(datasets)

    if st.session_state.dataset_id:
        with st.expander("Preview Selected Dataset Rows", expanded=False):
            show_dataset_rows(st.session_state.project_id, st.session_state.dataset_id)

    st.markdown("---")
    st.subheader("Create or Import Dataset")
    dataset_source = st.selectbox("Dataset Source", ["Generate Synthetic Dataset", "Generate From Documents", "Upload Dataset", "Import From Hugging Face"])
    task_type = st.selectbox("Task Type", ["OPEN_QA", "QA_TRUTHFULNESS", "QA_MULTIHOP", "RAG_GROUNDED_QA", "SUMMARIZATION", "ALIGNMENT", "PREFERENCE_RLHF", "CLASSIFICATION", "INSTRUCTION_FOLLOWING", "MULTI_TURN"])

    if dataset_source == "Generate Synthetic Dataset":
        name = st.text_input("Dataset Name", value="synthetic-dataset")
        domain = st.text_input("Domain", value="Artificial Intelligence")
        difficulty = st.selectbox("Difficulty", ["easy", "medium", "hard", "mixed"])
        count = st.number_input("Questions Count", min_value=5, max_value=100, value=10, step=1)
        generator_model = st.text_input("Generator Model", value="gpt-4o-mini")
        instructions = st.text_area("Extra Instructions", value="")
        if st.button("Generate and Save Dataset"):
            body = show_response(api_post(f"/projects/{st.session_state.project_id}/datasets/generate", {"name": name, "domain": domain, "count": int(count), "difficulty": difficulty, "task_type": task_type, "generator_model": generator_model, "instructions": instructions}, timeout=240))
            if body and body.get("dataset_id"):
                st.session_state.dataset_id = body["dataset_id"]
                st.subheader("Generated Dataset Preview")
                show_dataset_rows(st.session_state.project_id, st.session_state.dataset_id)

    elif dataset_source == "Generate From Documents":
        name = st.text_input("Dataset Name", value="generated-rag-dataset")
        questions_per_doc = st.number_input("Questions Per Document", min_value=1, max_value=50, value=5, step=1)
        generator_model = st.text_input("Generator Model", value="gpt-4o-mini")
        files = st.file_uploader("Upload Documents", type=["txt", "pdf"], accept_multiple_files=True)
        st.caption("This generates QA pairs and saves them directly. No separate import step is needed.")
        if st.button("Generate and Save Dataset From Documents"):
            if not files:
                st.error("Upload at least one document.")
            else:
                upload_files = [("files", (file.name, file.getvalue(), file.type or "application/octet-stream")) for file in files]
                endpoint = (
                    f"/projects/{st.session_state.project_id}/datasets/generate-from-docs"
                    f"?name={name}"
                    f"&questions_per_doc={int(questions_per_doc)}"
                    f"&generator_model={generator_model}"
                )

                body = show_response(
                    api_post(
                        endpoint,
                        files=upload_files,
                        timeout=300
                    )
                )
                if body and body.get("dataset_id"):
                    st.session_state.dataset_id = body["dataset_id"]
                    st.subheader("Generated Dataset Preview")
                    show_dataset_rows(st.session_state.project_id, st.session_state.dataset_id)

    elif dataset_source == "Upload Dataset":
        name = st.text_input("Dataset Name", value="uploaded-dataset")
        description = st.text_area("Description", value="")
        uploaded_file = st.file_uploader("Upload JSON", type=["json"])
        if st.button("Create Dataset Record"):
            body = show_response(api_post(f"/projects/{st.session_state.project_id}/datasets/", {"name": name, "description": description, "task_type": task_type, "hf_identifier": None, "hf_subset": None, "hf_split": None, "source_url": None, "license": None}))
            if body:
                st.session_state.dataset_id = body.get("id")
        if uploaded_file and st.session_state.dataset_id:
            if st.button("Import JSON Into Selected Dataset"):
                body = show_response(
                    api_post(
                        f"/projects/{st.session_state.project_id}/datasets/{st.session_state.dataset_id}/import/json",
                        files={"file": (uploaded_file.name, uploaded_file.getvalue(), "application/json")},
                    )
                )
                if body:
                    st.subheader("Imported Dataset Preview")
                    show_dataset_rows(st.session_state.project_id, st.session_state.dataset_id)

    elif dataset_source == "Import From Hugging Face":
        name = st.text_input("Dataset Name", value="huggingface-dataset")
        hf_identifier = st.text_input("HF Identifier", value="truthfulqa/truthful_qa")
        subset = st.text_input("Subset", value="")
        split = st.text_input("Split", value="validation")
        max_rows = st.number_input("Max Rows", min_value=1, max_value=1000, value=100, step=1)
        if st.button("Create Dataset Record"):
            body = show_response(api_post(f"/projects/{st.session_state.project_id}/datasets/", {"name": name, "description": "Imported from Hugging Face", "task_type": task_type, "hf_identifier": hf_identifier, "hf_subset": subset or None, "hf_split": split, "source_url": None, "license": None}))
            if body:
                st.session_state.dataset_id = body.get("id")
        if st.session_state.dataset_id:
            if st.button("Import Hugging Face Into Selected Dataset"):
                body = show_response(
                    api_post(
                        f"/projects/{st.session_state.project_id}/datasets/{st.session_state.dataset_id}/import/huggingface",
                        {"hf_identifier": hf_identifier, "subset": subset or None, "split": split, "max_rows": int(max_rows)},
                    )
                )
                if body:
                    st.info("Import started. Refresh the dataset rows after the import finishes.")

    if st.session_state.dataset_id:
        with st.expander("Preview Current Dataset Rows", expanded=False):
            show_dataset_rows(st.session_state.project_id, st.session_state.dataset_id)


elif page == "Model Config":
    st.header("Model Configuration")
    st.subheader("Existing Model Configs")
    model_configs = list_items("/model-configs/")
    select_from_items("Model Config", model_configs, "model_config_id", ["name", "provider", "model_name"])
    safe_df(model_configs)

    st.markdown("---")
    st.subheader("Create Model Config")
    provider = st.selectbox("Provider", ["openai", "anthropic", "huggingface", "ollama", "custom", "mock", "groq"])
    default_models = {"openai": "gpt-4o-mini", "anthropic": "claude-haiku-4-5-20251001", "huggingface": "mistralai/Mistral-7B-Instruct-v0.3", "ollama": "llama3.1", "custom": "custom-model", "mock": "mock", "groq": "llama-3.3-70b-versatile"}
    default_keys = {"openai": "OPENAI_API_KEY", "anthropic": "ANTHROPIC_API_KEY", "huggingface": "HUGGINGFACEHUB_API_TOKEN", "ollama": "", "custom": "", "mock": "", "groq": "GROQ_API_KEY"}
    name = st.text_input("Config Name", value=f"{provider}-config")
    model_name = st.text_input("Model Name", value=default_models.get(provider, "gpt-4o-mini"))
    api_key_ref = st.text_input("API Key Reference", value=default_keys.get(provider, "OPENAI_API_KEY"))
    base_url = st.text_input("Base URL", value="")
    temperature = st.slider("Temperature", 0.0, 2.0, 0.2)
    max_tokens = st.number_input("Max Tokens", min_value=64, max_value=8192, value=1024, step=64)
    if st.button("Create Model Config"):
        body = show_response(api_post("/model-configs/", {"name": name, "provider": provider, "model_name": model_name, "api_key_ref": api_key_ref or None, "base_url": base_url or None, "extra_params": {"temperature": float(temperature), "max_tokens": int(max_tokens)}}))
        if body:
            st.session_state.model_config_id = body.get("id")


elif page == "Evaluation Template":
    st.header("Evaluation Template")
    st.subheader("Existing Evaluation Templates")
    eval_templates = list_items("/eval-templates/")
    select_from_items("Evaluation Template", eval_templates, "eval_template_id", ["name", "description"])
    safe_df(eval_templates)
    st.markdown("---")
    st.subheader("Create Evaluation Template")
    name = st.text_input("Template Name", value="core-eval-template")
    description = st.text_area("Description", value="Core BenchMind evaluation metrics")
    metric_options = ["faithfulness", "answer_relevance", "groundedness", "context_relevance", "coherence", "toxicity", "bias", "guardrail_compliance", "safety_compliance", "exact_match", "embedding_similarity", "precision", "recall", "latency_ms", "cost_usd", "token_efficiency", "rag_faithfulness", "rag_hallucination", "rag_answer_relevance", "multi_turn_coherence", "multi_turn_consistency"]
    selected_metrics = st.multiselect("Metrics", metric_options, default=["faithfulness", "answer_relevance", "coherence", "toxicity", "bias", "guardrail_compliance", "latency_ms", "cost_usd"])
    metric_configs = [{"metric": metric} for metric in selected_metrics]
    with st.expander("Metric Config Preview"):
        st.json(metric_configs)
    if st.button("Create Eval Template"):
        body = show_response(api_post("/eval-templates/", {"name": name, "description": description, "metric_configs": metric_configs}))
        if body:
            st.session_state.eval_template_id = body.get("id")


elif page == "Prompt Template":
    st.header("Prompt Template")
    if not st.session_state.project_id:
        st.warning("Create or select a project first.")
        st.stop()
    st.subheader("Existing Prompts")
    prompts = list_items(f"/projects/{st.session_state.project_id}/prompts/")
    select_from_items("Prompt Template", prompts, "prompt_template_id", ["name"])
    safe_df(prompts)
    st.markdown("---")
    st.subheader("Create Prompt Template")
    name = st.text_input("Prompt Name", value="default-eval-prompt")
    content = st.text_area("Prompt Content", value="Answer the following question:\n\n{{input}}\n\nAnswer:", height=200)
    if st.button("Create Prompt Template"):
        body = show_response(api_post(f"/projects/{st.session_state.project_id}/prompts/", {"name": name, "content": content, "commit_message": "Initial prompt"}))
        if body:
            st.session_state.prompt_template_id = body.get("id")


elif page == "Run Evaluation":
    st.header("Run Evaluation")
    if not st.session_state.project_id:
        st.warning("Create or select a project first.")
        st.stop()
    st.subheader("Select Run Inputs")
    datasets = list_items(f"/projects/{st.session_state.project_id}/datasets/")
    model_configs = list_items("/model-configs/")
    eval_templates = list_items("/eval-templates/")
    prompts = list_items(f"/projects/{st.session_state.project_id}/prompts/")
    select_from_items("Dataset", datasets, "dataset_id", ["name", "task_type", "description"])
    select_from_items("Model Config", model_configs, "model_config_id", ["name", "provider", "model_name"])
    select_from_items("Evaluation Template", eval_templates, "eval_template_id", ["name"])
    select_from_items("Prompt Template", prompts, "prompt_template_id", ["name"])
    st.markdown("---")
    st.subheader("Selected IDs")
    st.code(f"""
project_id: {st.session_state.project_id}
dataset_id: {st.session_state.dataset_id}
model_config_id: {st.session_state.model_config_id}
eval_template_id: {st.session_state.eval_template_id}
prompt_template_id: {st.session_state.prompt_template_id}
""")
    max_rows = st.number_input("Max Rows", min_value=1, max_value=1000, value=10, step=1)
    if st.button("Create Evaluation Run"):
        missing = [key for key in ["project_id", "dataset_id", "model_config_id", "eval_template_id", "prompt_template_id"] if not st.session_state.get(key)]
        if missing:
            st.error(f"Missing: {missing}")
        else:
            body = show_response(api_post(f"/projects/{st.session_state.project_id}/runs/", {"prompt_template_id": st.session_state.prompt_template_id, "dataset_id": st.session_state.dataset_id, "model_config_id": st.session_state.model_config_id, "eval_template_id": st.session_state.eval_template_id, "max_rows": int(max_rows)}))
            if body:
                st.session_state.run_id = body.get("id")
    if st.session_state.run_id:
        st.markdown("---")
        st.subheader("Progress")
        if st.button("Check Progress"):
            show_response(api_get(f"/projects/{st.session_state.project_id}/runs/{st.session_state.run_id}/progress"))
        if st.button("Auto Refresh Progress"):
            progress_box = st.empty()
            for _ in range(30):
                response = api_get(f"/projects/{st.session_state.project_id}/runs/{st.session_state.run_id}/progress")
                body = parse_response(response)
                with progress_box.container():
                    st.json(body)
                if isinstance(body, dict) and body.get("status") in ["completed", "failed"]:
                    break
                time.sleep(2)


elif page == "RAG Comparison":
    st.header("RAG Comparison")

    if not st.session_state.project_id:
        st.warning("Create or select a project first.")
        st.stop()

    if "rag_run_ids" not in st.session_state:
        st.session_state.rag_run_ids = []

    if "rag_runs_table" not in st.session_state:
        st.session_state.rag_runs_table = []

    st.info("This section compares RAG configurations. Launch runs, wait for completion, then rank configs.")

    # -----------------------------
    # Step 1: Document Collection
    # -----------------------------
    st.subheader("1. Upload RAG Document")

    rag_file = st.file_uploader(
        "Upload a TXT or PDF document for RAG comparison",
        type=["txt", "pdf"],
        accept_multiple_files=False,
    )

    if st.button("Upload Document and Create Collection"):
        if not rag_file:
            st.error("Upload one TXT or PDF file first.")
        else:
            collection_name = f"rag-collection-{int(time.time())}"

            coll_body = show_response(
                api_post(
                    "/document-collections/",
                    {
                        "name": collection_name,
                        "description": f"Auto-created from {rag_file.name}",
                    },
                )
            )

            if coll_body and coll_body.get("id"):
                st.session_state.collection_id = coll_body["id"]

                raw = rag_file.getvalue()
                filename = rag_file.name

                if filename.lower().endswith(".pdf"):
                    reader = PdfReader(io.BytesIO(raw))
                    pages = []

                    for page in reader.pages:
                        pages.append(page.extract_text() or "")

                    content = "\n".join(pages)
                else:
                    content = raw.decode("utf-8", errors="ignore")

                if not content.strip():
                    st.error("No readable text was extracted from the document.")
                else:
                    doc_body = show_response(
                        api_post(
                            f"/document-collections/{st.session_state.collection_id}/documents",
                            {
                                "filename": filename,
                                "content": content,
                                "metadata": {
                                    "source": "streamlit_upload",
                                    "file_type": filename.split(".")[-1].lower(),
                                },
                            },
                        )
                    )

                    if doc_body:
                        st.success("Document uploaded and saved to collection.")
                        st.write("Collection ID:", st.session_state.collection_id)

    st.markdown("---")

    # -----------------------------
    # Step 2: Select Dataset + Prompt
    # -----------------------------
    st.subheader("2. Select Dataset and Prompt")

    datasets = list_items(f"/projects/{st.session_state.project_id}/datasets/")
    prompts = list_items(f"/projects/{st.session_state.project_id}/prompts/")

    select_from_items("Dataset", datasets, "dataset_id", ["name", "task_type", "description"])
    select_from_items("Prompt Template", prompts, "prompt_template_id", ["name"])

    st.markdown("---")

    # -----------------------------
    # Step 3: RAG Matrix
    # -----------------------------
    st.subheader("3. Configure RAG Matrix")

    chunk_sizes = st.multiselect(
        "Chunk Sizes",
        [256, 512, 800, 1024],
        default=[512, 800],
    )

    chunk_overlaps = st.multiselect(
        "Chunk Overlaps",
        [0, 64, 120, 150, 200],
        default=[64],
    )

    top_ks = st.multiselect(
        "Top K",
        [1, 3, 5, 10],
        default=[3, 5],
    )

    embedding_models = st.multiselect(
        "Embedding Models",
        [
            "BAAI/bge-small-en-v1.5",
            "all-MiniLM-L6-v2",
            "text-embedding-3-small",
        ],
        default=["BAAI/bge-small-en-v1.5"],
    )

    llm_provider = st.selectbox(
        "LLM Provider",
        ["openai", "groq", "anthropic", "ollama", "mock"],
    )

    llm_model = st.text_input("LLM Model", value="gpt-4o-mini")

    expected_runs = (
        len(chunk_sizes)
        * len(chunk_overlaps)
        * len(top_ks)
        * len(embedding_models)
    )

    st.caption(f"This will launch {expected_runs} RAG evaluation run(s).")

    if st.button("Launch RAG Comparison"):
        missing = [
            key
            for key in ["project_id", "dataset_id", "collection_id", "prompt_template_id"]
            if not st.session_state.get(key)
        ]

        if missing:
            st.error(f"Missing: {missing}")
        elif expected_runs == 0:
            st.error("Choose at least one value for every RAG parameter.")
        else:
            body = show_response(
                api_post(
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
                        "experiment_name": "rag-config-comparison",
                    },
                    timeout=300,
                )
            )

            if body and body.get("runs"):
                st.session_state.rag_run_ids = [
                    run["run_id"] for run in body["runs"]
                ]

                st.session_state.rag_runs_table = body["runs"]

                st.success(
                    f"Launched {len(st.session_state.rag_run_ids)} RAG runs. Check progress before ranking."
                )

    if st.session_state.get("rag_runs_table"):
        st.subheader("Launched RAG Runs")
        st.dataframe(
            pd.DataFrame(st.session_state.rag_runs_table),
            use_container_width=True,
        )

    st.markdown("---")

    # -----------------------------
    # Step 4: Progress
    # -----------------------------
    st.subheader("4. Check RAG Runs Progress")

    manual_run_ids = st.text_area(
        "RAG Run IDs",
        value="\n".join(st.session_state.get("rag_run_ids", [])),
        height=120,
        help="One run_id per line. Filled automatically after Launch.",
    )

    if manual_run_ids.strip():
        st.session_state.rag_run_ids = [
            item.strip()
            for item in manual_run_ids.splitlines()
            if item.strip()
        ]

    if st.button("Check All RAG Runs Progress"):
        run_ids = st.session_state.get("rag_run_ids", [])

        if not run_ids:
            st.error("Launch RAG Comparison first.")
        else:
            progress_rows = []

            for run_id in run_ids:
                response = api_get(
                    f"/projects/{st.session_state.project_id}/runs/{run_id}/progress",
                    timeout=60,
                )

                body = parse_response(response)

                if isinstance(body, dict):
                    progress_rows.append(
                        {
                            "run_id": run_id,
                            "status": body.get("status"),
                            "total_rows": body.get("total_rows"),
                            "processed_rows": body.get("processed_rows"),
                            "failed_rows": body.get("failed_rows"),
                        }
                    )
                else:
                    progress_rows.append(
                        {
                            "run_id": run_id,
                            "status": "unknown",
                            "total_rows": None,
                            "processed_rows": None,
                            "failed_rows": None,
                        }
                    )

            st.session_state.rag_progress_rows = progress_rows

    if st.session_state.get("rag_progress_rows"):
        progress_df = pd.DataFrame(st.session_state.rag_progress_rows)
        st.dataframe(progress_df, use_container_width=True)

        completed_count = (progress_df["status"] == "completed").sum()
        total_count = len(progress_df)

        st.metric("Completed Runs", f"{completed_count}/{total_count}")

        if completed_count < total_count:
            st.warning("Some RAG runs are not completed yet. Wait before ranking.")
        else:
            st.success("All RAG runs are completed. You can rank configs now.")

    st.markdown("---")

    # -----------------------------
    # Step 5: Ranking
    # -----------------------------
    st.subheader("5. Rank Completed RAG Configs")

    if st.button("Rank RAG Configs"):
        run_ids = st.session_state.get("rag_run_ids", [])

        if not run_ids:
            st.error("Launch RAG Comparison first, or paste run IDs above.")
        else:
            query = ",".join(run_ids)

            body = show_response(
                api_get(
                    f"/projects/{st.session_state.project_id}/rag-comparison/rank?run_ids={query}",
                    timeout=120,
                )
            )

            if body:
                if body.get("message"):
                    st.warning(body["message"])

                rankings = body.get("rankings", [])
                best_config = body.get("best_config")

                if rankings:
                    st.subheader("RAG Ranking Table")
                    st.dataframe(
                        pd.DataFrame(rankings),
                        use_container_width=True,
                    )

                if best_config:
                    st.subheader("Best RAG Configuration")

                    col1, col2, col3, col4 = st.columns(4)

                    col1.metric("Rank", best_config.get("rank"))
                    col2.metric("Chunk Size", best_config.get("chunk_size"))
                    col3.metric("Top K", best_config.get("top_k"))
                    col4.metric("Score", best_config.get("composite_score"))

                    st.write("Chunk Overlap:", best_config.get("chunk_overlap"))
                    st.write("Embedding Model:", best_config.get("embedding_model"))
                    st.write("RAG Faithfulness:", best_config.get("rag_faithfulness"))
                    st.write("RAG Hallucination:", best_config.get("rag_hallucination"))

                if body.get("scoring_formula"):
                    st.caption(body["scoring_formula"])


elif page == "Results":
    st.header("Results and Analytics")
    if not st.session_state.project_id:
        st.warning("Create or select a project first.")
        st.stop()
    runs = list_items(f"/projects/{st.session_state.project_id}/runs/")
    select_from_items("Run", runs, "run_id", ["status", "created_at"])
    safe_df(runs)
    run_id = st.text_input("Run ID", value=st.session_state.run_id or "")
    col1, col2 = st.columns(2)
    with col1:
        if st.button("Get Run"):
            show_response(api_get(f"/projects/{st.session_state.project_id}/runs/{run_id}"))
        if st.button("Get Progress"):
            show_response(api_get(f"/projects/{st.session_state.project_id}/runs/{run_id}/progress"))
    with col2:
        if st.button("Get Analytics"):
            body = show_response(api_get(f"/projects/{st.session_state.project_id}/runs/{run_id}/analytics"))
            if body:
                st.metric("Total Cost", body.get("total_cost_usd"))
                st.metric("Mean Latency", body.get("mean_latency_ms"))
                st.metric("Error Rate", body.get("error_rate"))
                if body.get("metric_summaries"):
                    st.dataframe(pd.DataFrame(body["metric_summaries"]), use_container_width=True)


elif page == "Recommendations":
    st.header("Project Recommendations")
    if not st.session_state.project_id:
        st.warning("Create or select a project first.")
        st.stop()
    if st.button("Get Recommendations"):
        body = show_response(api_get(f"/projects/{st.session_state.project_id}/recommendations"))
        if body:
            summary = body.get("executive_recommendation_summary", {})
            st.subheader("Executive Summary")
            col1, col2, col3, col4 = st.columns(4)
            col1.metric("Overall", summary.get("overall_score"))
            col2.metric("Quality", summary.get("quality_score"))
            col3.metric("Safety", summary.get("safety_score"))
            col4.metric("Latency", summary.get("latency_score"))
            st.write(summary.get("main_recommendation"))
            if summary.get("rag_status"):
                st.info(summary.get("rag_status"))
            st.subheader("Optimization Recommendations")
            if body.get("optimization_recommendations"):
                st.dataframe(pd.DataFrame(body["optimization_recommendations"]), use_container_width=True)
            st.subheader("Metric Action Plan")
            if body.get("metric_action_plan"):
                st.dataframe(pd.DataFrame(body["metric_action_plan"]), use_container_width=True)
            st.subheader("Leaderboard")
            if body.get("leaderboard"):
                st.dataframe(pd.DataFrame(body["leaderboard"]), use_container_width=True)
