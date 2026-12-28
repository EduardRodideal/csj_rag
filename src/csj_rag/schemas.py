from datetime import date
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, HttpUrl


class Chamber(StrEnum):
    CIVIL = "civil"
    PENAL = "penal"
    CONTENCIOS_ADMINISTRATIV = "contencios_administrativ"
    PLENUM = "plen"
    UNKNOWN = "unknown"


class DecisionKind(StrEnum):
    ADMISSIBILITY = "admissibility"
    MERITS_CASSATION = "merits_cassation"
    EXPLANATORY_RULING = "explanatory_ruling"
    UNKNOWN = "unknown"


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class CaseDocument(StrictModel):
    doc_id: str = Field(min_length=1)
    docket_number: str = Field(min_length=1)
    decision_date: date | None = None
    chamber: Chamber = Chamber.UNKNOWN
    decision_kind: DecisionKind = DecisionKind.UNKNOWN
    cited_articles: tuple[str, ...] = ()
    source_url: HttpUrl
    content_sha256: str = Field(min_length=64, max_length=64)
    full_text: str = Field(min_length=1)


class CaseChunk(StrictModel):
    chunk_id: str = Field(min_length=1)
    doc_id: str = Field(min_length=1)
    section: str = Field(min_length=1)
    chunk_index: int = Field(ge=0)
    text: str = Field(min_length=1)


class PrecedentCitation(StrictModel):
    doc_id: str = Field(min_length=1)
    chunk_id: str = Field(min_length=1)
    docket_number: str = Field(min_length=1)
    source_url: HttpUrl
    supporting_quote: str = Field(min_length=1)


class PrecedentAnalysis(StrictModel):
    query_summary: str = Field(min_length=1)
    abstained: bool = False
    abstention_reason: str | None = None
    matches: tuple[PrecedentCitation, ...] = ()
    procedural_caveats: tuple[str, ...] = ()