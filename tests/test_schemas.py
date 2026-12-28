import pytest
from pydantic import ValidationError

from csj_rag.schemas import CaseDocument, PrecedentAnalysis, PrecedentCitation


@pytest.fixture
def case_document_data() -> dict[str, str]:
    return {
        "doc_id": "doc-1",
        "docket_number": "1/2024",
        "source_url": "https://example.com/case",
        "content_sha256": "a" * 64,
        "full_text": "Decision text",
    }


def test_case_document_rejects_missing_required_field(
    case_document_data: dict[str, str],
) -> None:
    del case_document_data["full_text"]

    with pytest.raises(ValidationError, match="full_text"):
        CaseDocument.model_validate(case_document_data)


def test_case_document_rejects_extra_field(
    case_document_data: dict[str, str],
) -> None:
    case_document_data["unexpected"] = "value"

    with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
        CaseDocument.model_validate(case_document_data)


def test_precedent_analysis_preserves_immutable_tuples() -> None:
    citation = PrecedentCitation.model_validate(
        {
            "doc_id": "doc-1",
            "chunk_id": "chunk-1",
            "docket_number": "1/2024",
            "source_url": "https://example.com/case",
            "supporting_quote": "Supporting passage",
        }
    )
    analysis = PrecedentAnalysis(
        query_summary="query",
        matches=(citation,),
        procedural_caveats=("caveat",),
    )

    assert analysis.matches == (citation,)
    assert isinstance(analysis.matches, tuple)
    assert analysis.procedural_caveats == ("caveat",)
    assert isinstance(analysis.procedural_caveats, tuple)
    assert not hasattr(analysis.procedural_caveats, "__setitem__")
    with pytest.raises(ValidationError):
        analysis.procedural_caveats = ("changed",)