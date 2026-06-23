"""
Webhook delivery with retry.

Fire-and-forget: evaluation pipeline calls fire_webhooks_for_run() which
dispatches one deliver_webhook task per active subscription. If delivery
fails (non-2xx or network error) the task auto-retries up to 4 times with
exponential backoff (10s, 40s, 160s, 640s — max ~15 min total wait).

HMAC-SHA256 signature is added to every request so the receiver can verify
the payload came from BenchMind.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import time
from datetime import datetime, timezone

import httpx
import structlog
from celery import Task
from celery.exceptions import MaxRetriesExceededError

from app.workers.celery_app import celery_app

log = structlog.get_logger()

_MAX_RETRIES = 4
_RETRY_BACKOFF = 10          # seconds — doubles each retry (10, 40, 160, 640)
_DELIVERY_TIMEOUT = 10       # seconds per HTTP request


# ─────────────────────────────────────────────────────────────────────────────
# Celery task
# ─────────────────────────────────────────────────────────────────────────────

@celery_app.task(
    bind=True,
    name="deliver_webhook",
    max_retries=_MAX_RETRIES,
    acks_late=True,
    ignore_result=True,
)
def deliver_webhook(
    self: Task,
    url: str,
    payload: dict,
    secret_hash: str,
    subscription_id: str,
) -> None:
    """
    Deliver one webhook event to `url`. Retries with exponential backoff on
    connection errors or non-2xx responses. Stops after 4 retries (~15 min).
    """
    body = json.dumps(payload, default=str).encode()
    signature = _sign(body, secret_hash)
    attempt = self.request.retries + 1

    try:
        with httpx.Client(timeout=_DELIVERY_TIMEOUT) as client:
            resp = client.post(
                url,
                content=body,
                headers={
                    "Content-Type": "application/json",
                    "X-BenchMind-Signature": signature,
                    "X-BenchMind-Event": payload.get("event", "unknown"),
                    "X-BenchMind-Delivery": self.request.id or "",
                },
            )

        if 200 <= resp.status_code < 300:
            log.info(
                "webhook_delivered",
                subscription_id=subscription_id,
                url=url,
                status=resp.status_code,
                attempt=attempt,
            )
            return

        # Non-2xx: log and retry
        log.warning(
            "webhook_non_2xx",
            subscription_id=subscription_id,
            url=url,
            status=resp.status_code,
            attempt=attempt,
            max_retries=_MAX_RETRIES,
        )
        _retry(self, url, subscription_id, attempt)

    except (httpx.ConnectError, httpx.TimeoutException, httpx.RequestError) as exc:
        log.warning(
            "webhook_network_error",
            subscription_id=subscription_id,
            url=url,
            error=str(exc),
            attempt=attempt,
            max_retries=_MAX_RETRIES,
        )
        _retry(self, url, subscription_id, attempt)

    except MaxRetriesExceededError:
        log.error(
            "webhook_max_retries_exceeded",
            subscription_id=subscription_id,
            url=url,
            attempts=_MAX_RETRIES + 1,
        )


def _retry(task: Task, url: str, subscription_id: str, attempt: int) -> None:
    delay = _RETRY_BACKOFF * (4 ** (attempt - 1))
    try:
        raise task.retry(countdown=delay)
    except MaxRetriesExceededError:
        log.error(
            "webhook_max_retries_exceeded",
            subscription_id=subscription_id,
            url=url,
        )


def _sign(body: bytes, secret_hash: str) -> str:
    """HMAC-SHA256 signature over the raw JSON body using the stored secret hash."""
    return "sha256=" + hmac.new(secret_hash.encode(), body, hashlib.sha256).hexdigest()


# ─────────────────────────────────────────────────────────────────────────────
# Helper called from evaluation pipeline
# ─────────────────────────────────────────────────────────────────────────────

async def fire_webhooks_for_run(
    workspace_id: str,
    run_id: str,
    event: str,
    extra: dict | None = None,
) -> None:
    """
    Query active webhook subscriptions for this workspace that listen to
    `event`, then dispatch one `deliver_webhook` Celery task per subscription.

    Called from tasks._run_pipeline() after run completes or fails.
    """
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
    from sqlalchemy import select
    from app.models import WebhookSubscription
    from app.config import get_settings

    settings = get_settings()
    engine = create_async_engine(settings.database_url, pool_pre_ping=True)
    Session = async_sessionmaker(engine, expire_on_commit=False)

    try:
        async with Session() as db:
            subs = (await db.scalars(
                select(WebhookSubscription).where(
                    WebhookSubscription.workspace_id == workspace_id,
                    WebhookSubscription.is_active.is_(True),
                )
            )).all()

            payload = {
                "event": event,
                "run_id": run_id,
                "workspace_id": workspace_id,
                "timestamp": datetime.now(timezone.utc).isoformat(),
                **(extra or {}),
            }

            dispatched = 0
            for sub in subs:
                if event in (sub.events or []):
                    deliver_webhook.delay(
                        url=sub.url,
                        payload=payload,
                        secret_hash=sub.secret_hash,
                        subscription_id=str(sub.id),
                    )
                    dispatched += 1

            if dispatched:
                # NB: don't pass event= to the logger — "event" is structlog's
                # reserved key for the message itself (collision → TypeError).
                log.info("webhooks_dispatched", event_name=event, run_id=run_id, count=dispatched)
    finally:
        await engine.dispose()
