"""
عميل HTTP بسيط للتواصل مع BenchMind API.

يخزّن التوكن في session_state ويضيفه تلقائيًا لكل طلب، ويجدّده عند انتهائه.
كل الدوال تُرجع (ok, data) — data إما JSON أو رسالة خطأ نصية.
"""
from __future__ import annotations

import requests
import streamlit as st
import persist

# 127.0.0.1 (not "localhost"): on Windows "localhost" can resolve to IPv6 (::1)
# while uvicorn binds IPv4, causing intermittent "connection refused" errors.
DEFAULT_BASE = "http://127.0.0.1:8000/api/v1"
TIMEOUT = 60


def base_url() -> str:
    return st.session_state.get("api_base", DEFAULT_BASE).rstrip("/")


def _headers(auth: bool = True) -> dict:
    h = {"Content-Type": "application/json"}
    if auth and st.session_state.get("access_token"):
        h["Authorization"] = f"Bearer {st.session_state['access_token']}"
    return h


def _parse(resp: requests.Response):
    """يفك استجابة الـ API إلى (ok, data) مع رسالة خطأ مقروءة."""
    ok = 200 <= resp.status_code < 300
    if resp.status_code == 204:
        return True, {}
    try:
        data = resp.json()
    except ValueError:
        data = {"detail": resp.text or f"HTTP {resp.status_code}"}
    if not ok:
        detail = data.get("detail", data) if isinstance(data, dict) else data
        if isinstance(detail, list):  # أخطاء التحقق من Pydantic
            detail = "; ".join(
                f"{'.'.join(str(p) for p in e.get('loc', []))}: {e.get('msg', '')}"
                for e in detail
            )
        return False, str(detail)
    return True, data


def _request(method: str, path: str, *, auth: bool = True, retry: bool = True,
             timeout=None, **kwargs):
    url = f"{base_url()}{path}"
    try:
        resp = requests.request(method, url, headers=_headers(auth),
                                timeout=timeout or TIMEOUT, **kwargs)
    except requests.exceptions.ConnectionError:
        return False, f"تعذّر الاتصال بالخادم على {base_url()} — تأكد أن الباك اند يعمل."
    except requests.exceptions.RequestException as e:
        return False, str(e)

    # محاولة تجديد التوكن مرة واحدة عند 401
    if resp.status_code == 401 and auth:
        if retry and st.session_state.get("refresh_token") and _refresh():
            return _request(method, path, auth=auth, retry=False, timeout=timeout, **kwargs)
        # Invalid or expired authentication state; clear saved session.
        logout()
        return False, "Session expired or invalid token. Please sign in again."
    return _parse(resp)


# ── Auth ────────────────────────────────────────────────────────────────────

def register(email: str, password: str, workspace_name: str):
    return _request("POST", "/auth/register", auth=False,
                    json={"email": email, "password": password,
                          "workspace_name": workspace_name})


def login(email: str, password: str):
    return _request("POST", "/auth/login", auth=False,
                    json={"email": email, "password": password})


def _refresh() -> bool:
    ok, data = _request("POST", "/auth/refresh", auth=False, retry=False,
                        json={"refresh_token": st.session_state.get("refresh_token", "")})
    if ok and isinstance(data, dict):
        save_tokens(data)
        return True
    return False


def me():
    return _request("GET", "/auth/me")


def save_tokens(data: dict) -> None:
    st.session_state["access_token"] = data.get("access_token")
    st.session_state["refresh_token"] = data.get("refresh_token")


def logout() -> None:
    for k in ("access_token", "refresh_token", "user", "current_project"):
        st.session_state.pop(k, None)
    persist.clear()


# ── Projects ────────────────────────────────────────────────────────────────

def list_projects(page: int = 1, page_size: int = 100):
    return _request("GET", f"/projects/?page={page}&page_size={page_size}")


def create_project(name: str, description: str | None = None):
    return _request("POST", "/projects/", json={"name": name, "description": description})


# ── Datasets ────────────────────────────────────────────────────────────────

def list_datasets(project_id: str, page: int = 1, page_size: int = 100):
    return _request("GET", f"/projects/{project_id}/datasets/?page={page}&page_size={page_size}")


def create_dataset(project_id: str, body: dict):
    return _request("POST", f"/projects/{project_id}/datasets/", json=body)


def import_huggingface(project_id: str, dataset_id: str, body: dict):
    return _request("POST",
                    f"/projects/{project_id}/datasets/{dataset_id}/import/huggingface",
                    json=body)


def list_rows(project_id: str, dataset_id: str, page: int = 1, page_size: int = 20):
    return _request("GET",
                    f"/projects/{project_id}/datasets/{dataset_id}/rows"
                    f"?page={page}&page_size={page_size}")


# ── Prompts ─────────────────────────────────────────────────────────────────

def list_prompts(project_id: str, page: int = 1, page_size: int = 100):
    return _request("GET", f"/projects/{project_id}/prompts/?page={page}&page_size={page_size}")


def create_prompt(project_id: str, body: dict):
    return _request("POST", f"/projects/{project_id}/prompts/", json=body)


# ── Model configs ───────────────────────────────────────────────────────────

def list_model_configs(page: int = 1, page_size: int = 100):
    return _request("GET", f"/model-configs/?page={page}&page_size={page_size}")


def create_model_config(body: dict):
    return _request("POST", "/model-configs/", json=body)


# ── Eval templates ──────────────────────────────────────────────────────────

def list_eval_templates(page: int = 1, page_size: int = 100):
    return _request("GET", f"/eval-templates/?page={page}&page_size={page_size}")


def create_eval_template(body: dict):
    return _request("POST", "/eval-templates/", json=body)


# ── Runs ────────────────────────────────────────────────────────────────────

def list_runs(project_id: str, page: int = 1, page_size: int = 100):
    return _request("GET", f"/projects/{project_id}/runs/?page={page}&page_size={page_size}")


def create_run(project_id: str, body: dict):
    return _request("POST", f"/projects/{project_id}/runs/", json=body)


def run_progress(project_id: str, run_id: str):
    return _request("GET", f"/projects/{project_id}/runs/{run_id}/progress")


def run_analytics(project_id: str, run_id: str):
    return _request("GET", f"/projects/{project_id}/runs/{run_id}/analytics")


# ── Usage ───────────────────────────────────────────────────────────────────

def usage_summary(days: int = 7):
    return _request("GET", f"/usage/summary?days={days}")


# ── Analytics / comparison / experiments ─────────────────────────────────────

def analytics_comparison(project_id: str, run_ids):
    """Multi-run comparison table (PRD §7.5). run_ids: list or comma-separated str."""
    ids = ",".join(run_ids) if isinstance(run_ids, (list, tuple)) else str(run_ids)
    return _request("GET", f"/projects/{project_id}/analytics/comparison?run_ids={ids}")


def analytics_recommendation(project_id: str, run_ids,
                             w_quality: float = 0.6, w_cost: float = 0.2,
                             w_latency: float = 0.2):
    """Best-config recommendation (PRD §2 + §13). Ranks runs by a weighted blend
    of quality, cost, and latency and returns the recommended one + rationale."""
    ids = ",".join(run_ids) if isinstance(run_ids, (list, tuple)) else str(run_ids)
    return _request(
        "GET",
        f"/projects/{project_id}/analytics/recommendation"
        f"?run_ids={ids}&w_quality={w_quality}&w_cost={w_cost}&w_latency={w_latency}",
    )


def analytics_regression(project_id: str, candidate_run_id: str,
                         baseline_run_id: str | None = None,
                         epsilon: float = 0.02, judge_epsilon: float = 0.05):
    """Regression gate (PRD §7.6/§13). Fails if a TRUSTED metric regressed vs the
    baseline; uncalibrated judge metrics are report-only. baseline defaults to the
    candidate run's stored baseline_run_id."""
    q = (f"candidate_run_id={candidate_run_id}"
         f"&epsilon={epsilon}&judge_epsilon={judge_epsilon}")
    if baseline_run_id:
        q += f"&baseline_run_id={baseline_run_id}"
    return _request("GET", f"/projects/{project_id}/analytics/regression?{q}")


def run_traces(project_id: str, run_id: str):
    """Per-row observability traces (latency / tokens / errors) for a run."""
    return _request("GET", f"/projects/{project_id}/runs/{run_id}/traces")


def list_experiments(project_id: str):
    return _request("GET", f"/projects/{project_id}/experiments/")


# ── Judge calibration (PRD §13/§15) ───────────────────────────────────────────

def run_calibration(body: dict):
    # Calibration calls the LLM judge once per golden item (~21), so it can take
    # a few minutes on the free tier — well beyond the default 60s read timeout.
    return _request("POST", "/calibration/run", json=body, timeout=600)


# ── Binary downloads: reports / exports (PDF · XLSX · plots ZIP · CSV · JSONL) ─

def download(path: str, _retry: bool = True):
    """Fetch a binary endpoint. Returns (ok, content_bytes | error_str, content_type)."""
    url = f"{base_url()}{path}"
    try:
        resp = requests.get(url, headers=_headers(), timeout=TIMEOUT)
    except requests.exceptions.ConnectionError:
        return False, f"تعذّر الاتصال بالخادم على {base_url()}.", None
    except requests.exceptions.RequestException as e:
        return False, str(e), None
    if resp.status_code == 401 and _retry and st.session_state.get("refresh_token") and _refresh():
        return download(path, _retry=False)
    if not (200 <= resp.status_code < 300):
        try:
            msg = resp.json().get("detail", resp.text)
        except ValueError:
            msg = resp.text or f"HTTP {resp.status_code}"
        return False, str(msg), None
    return True, resp.content, resp.headers.get("content-type", "")


_EXPORT_PATHS = {
    "csv":        ("report/csv",        "csv"),
    "plots":      ("report/plots",      "zip"),
    "xlsx":       ("export/xlsx",       "xlsx"),
    "pdf":        ("export/pdf",        "pdf"),
    "finetune":   ("export/finetune",   "jsonl"),
    "preference": ("export/preference", "jsonl"),
}


def export_run(project_id: str, run_id: str, fmt: str):
    """fmt ∈ {csv, plots, xlsx, pdf, finetune, preference}. Returns (ok, bytes|err, ext)."""
    seg, ext = _EXPORT_PATHS[fmt]
    ok, content, _ctype = download(f"/projects/{project_id}/runs/{run_id}/{seg}")
    return ok, content, ext


# ── رفع ملفات (multipart) — لا نضع Content-Type: json ────────────────────────

def _upload(method: str, path: str, *, files=None, data=None, retry: bool = True):
    url = f"{base_url()}{path}"
    headers = {}
    if st.session_state.get("access_token"):
        headers["Authorization"] = f"Bearer {st.session_state['access_token']}"
    try:
        resp = requests.request(method, url, headers=headers, files=files,
                                data=data, timeout=300)
    except requests.exceptions.ConnectionError:
        return False, f"تعذّر الاتصال بالخادم على {base_url()}."
    except requests.exceptions.RequestException as e:
        return False, str(e)
    if resp.status_code == 401 and retry and st.session_state.get("refresh_token") and _refresh():
        return _upload(method, path, files=files, data=data, retry=False)
    return _parse(resp)


# ── Dataset generation / import ──────────────────────────────────────────────

def generate_dataset(project_id: str, body: dict):
    """توليد بيانات اصطناعية من مجال (LLM). body: name/domain/count/difficulty/task_type/generator_model."""
    return _request("POST", f"/projects/{project_id}/datasets/generate", json=body)


def generate_dataset_from_docs(project_id: str, file_tuples, name: str,
                               questions_per_doc: int = 15, generator_model: str = "gpt-4o-mini"):
    """توليد QA dataset من مستندات مرفوعة. file_tuples: list of (filename, bytes, mime)."""
    files = [("files", ft) for ft in file_tuples]
    data = {"name": name, "questions_per_doc": str(questions_per_doc),
            "generator_model": generator_model}
    return _upload("POST", f"/projects/{project_id}/datasets/generate-from-docs",
                   files=files, data=data)


def import_json(project_id: str, dataset_id: str, filename: str, content_bytes: bytes):
    """رفع ملف JSON (صفوف DataRow) إلى مجموعة بيانات."""
    files = {"file": (filename, content_bytes, "application/json")}
    return _upload("POST", f"/projects/{project_id}/datasets/{dataset_id}/import/json",
                   files=files)


# ── RAG: collections + documents ─────────────────────────────────────────────

def list_collections():
    return _request("GET", "/document-collections/")


def create_collection(name: str, description: str | None = None):
    return _request("POST", "/document-collections/",
                    json={"name": name, "description": description})


def add_document(collection_id: str, filename: str, content: str):
    return _request("POST", f"/document-collections/{collection_id}/documents",
                    json={"filename": filename, "content": content})


def list_documents(collection_id: str):
    return _request("GET", f"/document-collections/{collection_id}/documents")


# ── RAG comparison ───────────────────────────────────────────────────────────

def launch_rag_comparison(project_id: str, body: dict):
    return _request("POST", f"/projects/{project_id}/rag-comparison", json=body)


def rank_rag_configs(project_id: str, run_ids):
    ids = ",".join(run_ids) if isinstance(run_ids, (list, tuple)) else str(run_ids)
    return _request("GET", f"/projects/{project_id}/rag-comparison/rank?run_ids={ids}")


# ── Recommendations (prompt suggestions) ─────────────────────────────────────

def prompt_suggestions(project_id: str, run_id: str):
    return _request("GET", f"/projects/{project_id}/runs/{run_id}/prompt-suggestions")
