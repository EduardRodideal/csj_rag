import hashlib
import json
import math
import threading
import time
from datetime import UTC, datetime
from pathlib import Path

import httpx
from pydantic import BaseModel, ConfigDict

_REQUEST_TIMEOUT_SECONDS = 20.0
_USER_AGENT = "csj-rag/0.1.0 (CSJ decision research)"
_RATE_LIMIT_LOCK = threading.Lock()
_LAST_REQUEST_AT: float | None = None


class FetchRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    url: str
    status_code: int
    fetched_at: datetime
    content_sha256: str
    raw_path: Path | None
    is_pdf: bool


def _wait_for_minimum_delay(min_delay_seconds: float) -> None:
    global _LAST_REQUEST_AT

    with _RATE_LIMIT_LOCK:
        now = time.monotonic()
        if _LAST_REQUEST_AT is not None:
            remaining = min_delay_seconds - (now - _LAST_REQUEST_AT)
            if remaining > 0:
                time.sleep(remaining)
                now = time.monotonic()
        _LAST_REQUEST_AT = now


def _append_log_entry(log_path: Path, entry: dict[str, object]) -> None:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("a", encoding="utf-8") as log_file:
        log_file.write(json.dumps(entry, ensure_ascii=False) + "\n")


def _record_response(
    url: str, response: httpx.Response, raw_dir: Path, log_path: Path
) -> FetchRecord:
    content = response.content
    content_sha256 = hashlib.sha256(content).hexdigest()
    is_pdf = 200 <= response.status_code < 300 and content.startswith(b"%PDF-")
    raw_path: Path | None = None

    if is_pdf:
        raw_path = raw_dir / f"{content_sha256}.pdf"
        if not raw_path.exists():
            raw_dir.mkdir(parents=True, exist_ok=True)
            raw_path.write_bytes(content)

    record = FetchRecord(
        url=url,
        status_code=response.status_code,
        fetched_at=datetime.now(UTC),
        content_sha256=content_sha256,
        raw_path=raw_path,
        is_pdf=is_pdf,
    )
    _append_log_entry(log_path, record.model_dump(mode="json"))
    return record


def fetch_decision_pdf(
    url: str,
    raw_dir: Path,
    log_path: Path,
    *,
    client: httpx.Client | None = None,
    min_delay_seconds: float = 1.0,
    max_retries: int = 3,
) -> FetchRecord:
    if not math.isfinite(min_delay_seconds) or min_delay_seconds < 0:
        raise ValueError("min_delay_seconds must be a finite non-negative number")
    if max_retries < 0:
        raise ValueError("max_retries must be non-negative")

    def fetch_with_client(active_client: httpx.Client) -> FetchRecord:
        for attempt in range(max_retries + 1):
            _wait_for_minimum_delay(min_delay_seconds)
            try:
                response = active_client.get(
                    url,
                    headers={"User-Agent": _USER_AGENT},
                    timeout=_REQUEST_TIMEOUT_SECONDS,
                )
            except httpx.RequestError as exc:
                _append_log_entry(
                    log_path,
                    {
                        "url": url,
                        "attempt": attempt + 1,
                        "fetched_at": datetime.now(UTC).isoformat(),
                        "error": f"{type(exc).__name__}: {exc}",
                    },
                )
                if attempt < max_retries:
                    continue
                raise

            record = _record_response(url, response, raw_dir, log_path)
            retryable_status = response.status_code == 429 or (
                500 <= response.status_code <= 599
            )
            if retryable_status and attempt < max_retries:
                continue
            response.raise_for_status()
            return record
        raise RuntimeError("Fetch retry loop exited unexpectedly")

    if client is not None:
        return fetch_with_client(client)

    with httpx.Client(timeout=_REQUEST_TIMEOUT_SECONDS) as owned_client:
        return fetch_with_client(owned_client)