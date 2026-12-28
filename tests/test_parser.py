from datetime import date
from pathlib import Path

import pytest

from csj_rag.ingest.parser import ParseError, parse_decision_pdf
from csj_rag.schemas import Chamber


@pytest.fixture
def sample_pdf_bytes() -> bytes:
    return (Path(__file__).parent / "fixtures" / "csj_sample.pdf").read_bytes()


def test_parse_decision_pdf_extracts_case_metadata(sample_pdf_bytes: bytes) -> None:
    document = parse_decision_pdf(
        sample_pdf_bytes,
        source_url="https://jurisprudenta.csj.md/search_col_penal.php?id=sample",
        fetched_at=date(2026, 12, 28),
    )

    assert len(document.content_sha256) == 64
    assert document.docket_number == "1ra-1265/2023"
    assert document.decision_date == date(2026, 12, 23)
    assert document.chamber == Chamber.PENAL
    assert "[PAGE 1]" in document.full_text
    assert "învinuirea" in document.full_text
    assert any(
        "191" in citation or "427" in citation for citation in document.cited_articles
    )


@pytest.mark.parametrize("pdf_bytes", [b"", b"not-a-pdf", b"%PDF-not valid"])
def test_parse_decision_pdf_rejects_non_pdf_bytes(pdf_bytes: bytes) -> None:
    with pytest.raises(ParseError):
        parse_decision_pdf(
            pdf_bytes,
            source_url="https://jurisprudenta.csj.md/search_col_penal.php?id=sample",
            fetched_at=date(2026, 12, 28),
        )
