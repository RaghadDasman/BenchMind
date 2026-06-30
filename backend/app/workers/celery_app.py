from pathlib import Path
import os
import platform
import sys


def _ensure_windows_venv_python() -> None:
    """Fail fast if a Windows worker is started from global Python."""
    if platform.system() != "Windows":
        return
    if os.getenv("BENCHMIND_ALLOW_NON_VENV") == "1":
        return

    backend_dir = Path(__file__).resolve().parents[2]
    expected_python = backend_dir / ".venv" / "Scripts" / "python.exe"
    if not expected_python.exists():
        return

    actual = Path(sys.executable).resolve()
    expected = expected_python.resolve()
    if actual != expected:
        raise RuntimeError(
            "BenchMind Celery must run from backend\\.venv on Windows. "
            f"Current Python: {actual}. "
            f"Expected Python: {expected}. "
            "Start it with: .\\scripts\\start_celery_worker.ps1"
        )


_ensure_windows_venv_python()

from celery import Celery
from app.config import get_settings

settings = get_settings()

celery_app = Celery(
    "benchmind",
    broker=settings.celery_broker_url,
    backend=settings.celery_result_backend,
    include=["app.workers.tasks", "app.workers.webhook"],
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    task_track_started=True,
    task_acks_late=True,
    worker_prefetch_multiplier=1,   # fair distribution across workers
    task_soft_time_limit=3600,      # 1h soft limit
    task_time_limit=7200,           # 2h hard limit
    result_expires=86400,           # 24h result TTL
)
