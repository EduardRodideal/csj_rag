import hashlib
import json
from pathlib import Path

import httpx

from csj_rag.ingest.fetcher import FetchRecord, fetch_decision_pdf


def _read_log(log_path: Path) -> list[dict[str, object]]:
    return [
        json.loads(line)
        for line in log_path.read_text(encoding="utf-8").splitlines()
    ]


def test_fetch_decision_pdf_saves_pdf_and_logs_attempt(tmp_path: Path) -> None:
    pdf_bytes = b"%PDF-1.7\nsample decision"
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, content=pdf_bytes)

    raw_dir = tmp_path / "raw"
    log_path = tmp_path / "data" / "processed" / "fetch_log.jsonl"
    url = "https://jurisprudenta.csj.md/sample.pdf"
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        record = fetch_decision_pdf(
            url,
            raw_dir,
            log_path,
            client=client,
            min_delay_seconds=0,
        )

    expected_hash = hashlib.sha256(pdf_bytes).hexdigest()
    expected_path = raw_dir / f"{expected_hash}.pdf"
    assert isinstance(record, FetchRecord)
    assert record.is_pdf is True
    assert record.raw_path == expected_path
    assert expected_path.read_bytes() == pdf_bytes
    assert requests[0].headers["User-Agent"].startswith("csj-rag/")
    entries = _read_log(log_path)
    assert len(entries) == 1
    assert entries[0]["content_sha256"] == expected_hash
    assert entries[0]["raw_path"] == str(expected_path)


def test_fetch_decision_pdf_logs_non_pdf_response(tmp_path: Path) -> None:
    html_bytes = b"<html><body>Not a PDF</body></html>"
    log_path = tmp_path / "fetch_log.jsonl"
    url = "https://jurisprudenta.csj.md/unavailable"

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["User-Agent"].startswith("csj-rag/")
        return httpx.Response(
            200,
            content=html_bytes,
            headers={"Content-Type": "text/html"},
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        record = fetch_decision_pdf(
            url,
            tmp_path / "raw",
            log_path,
            client=client,
            min_delay_seconds=0,
        )

    assert record.is_pdf is False
    assert record.raw_path is None
    entries = _read_log(log_path)
    assert len(entries) == 1
    assert entries[0]["is_pdf"] is False
    assert entries[0]["raw_path"] is None


def test_fetch_decision_pdf_retries_transient_server_error(tmp_path: Path) -> None:
    pdf_bytes = b"%PDF-1.7\nrecovered decision"
    statuses = [503, 200]
    attempt_count = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempt_count
        assert request.headers["User-Agent"].startswith("csj-rag/")
        status_code = statuses[attempt_count]
        attempt_count += 1
        content = b"Service unavailable" if status_code == 503 else pdf_bytes
        return httpx.Response(status_code, content=content)

    log_path = tmp_path / "fetch_log.jsonl"
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        record = fetch_decision_pdf(
            "https://jurisprudenta.csj.md/sample.pdf",
            tmp_path / "raw",
            log_path,
            client=client,
            min_delay_seconds=0,
            max_retries=1,
        )

    assert attempt_count == 2
    assert record.status_code == 200
    assert record.is_pdf is True
    entries = _read_log(log_path)
    assert [entry["status_code"] for entry in entries] == [503, 200]
