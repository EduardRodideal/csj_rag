import hashlib
import io
import re
from datetime import date

from pypdf import PdfReader
from pypdf.errors import PdfReadError, PdfStreamError

from csj_rag.schemas import CaseDocument, Chamber, DecisionKind


class ParseError(ValueError):
    """Raised when a PDF does not contain a parseable decision."""


_DOCKET_LABEL_PATTERN = re.compile(
    r"\bDosarul\s+nr\.?\s*[:\-]?\s*(\d+[a-z]{1,4}-\d+/\d{2,4})\b",
    re.IGNORECASE,
)
_DOCKET_PATTERN = re.compile(r"\b\d+[a-z]{1,4}-\d+/\d{2,4}\b", re.IGNORECASE)
_ROMANIAN_DATE_PATTERN = re.compile(
    r"\b(?P<day>\d{1,2})\s+"
    r"(?P<month>ianuarie|februarie|martie|aprilie|mai|iunie|iulie|august|"
    r"septembrie|octombrie|noiembrie|decembrie)\s+"
    r"(?P<year>\d{4})\b",
    re.IGNORECASE,
)
_NUMERIC_DATE_PATTERN = re.compile(
    r"\b(?P<day>\d{1,2})[./](?P<month>\d{1,2})[./](?P<year>\d{4})\b"
)
_ISO_DATE_PATTERN = re.compile(r"\b(?P<year>\d{4})-(?P<month>\d{2})-(?P<day>\d{2})\b")
_ARTICLE_PATTERN = re.compile(
    r"\bart\.?\s*(?P<number>\d+[a-z]?)"
    r"(?:\s+alin\.?\s*\(\s*(?P<alin>\d+[a-z]?)\s*\))?"
    r"(?:\s+lit\.?\s*\(?\s*(?P<lit>[a-z])\s*\)?)?"
    r"(?:\s+pct\.?\s*(?P<pct>\d+)\s*\)?)?"
    r"(?:\s+(?P<law>Cod\s+de\s+procedură\s+penală|Cod\s+penal|CPP))?",
    re.IGNORECASE,
)
_MONTH_NUMBERS = {
    "ianuarie": 1,
    "februarie": 2,
    "martie": 3,
    "aprilie": 4,
    "mai": 5,
    "iunie": 6,
    "iulie": 7,
    "august": 8,
    "septembrie": 9,
    "octombrie": 10,
    "noiembrie": 11,
    "decembrie": 12,
}


def _extract_decision_date(text: str) -> date | None:
    matches = [
        (match.start(), match, _ROMANIAN_DATE_PATTERN)
        for match in _ROMANIAN_DATE_PATTERN.finditer(text)
    ]
    matches.extend(
        (match.start(), match, pattern)
        for pattern in (_NUMERIC_DATE_PATTERN, _ISO_DATE_PATTERN)
        for match in pattern.finditer(text)
    )

    standalone_matches = []
    for candidate in matches:
        start, match, _ = candidate
        line_start = text.rfind("\n", 0, start) + 1
        line_end = text.find("\n", match.end())
        if line_end == -1:
            line_end = len(text)
        if (
            not text[line_start:start].strip()
            and not text[match.end() : line_end].strip()
        ):
            standalone_matches.append(candidate)
    if standalone_matches:
        matches = standalone_matches

    for _, match, pattern in sorted(matches, key=lambda item: item[0]):
        day = int(match.group("day"))
        month_text = match.group("month")
        month = (
            _MONTH_NUMBERS[month_text.casefold()]
            if pattern is _ROMANIAN_DATE_PATTERN
            else int(month_text)
        )
        try:
            return date(int(match.group("year")), month, day)
        except ValueError:
            continue
    return None


def _extract_cited_articles(text: str) -> tuple[str, ...]:
    citations: dict[str, None] = {}
    for match in _ARTICLE_PATTERN.finditer(text):
        citation = f"art. {match.group('number')}"
        if alin := match.group("alin"):
            citation += f" alin. ({alin})"
        if lit := match.group("lit"):
            citation += f" lit. {lit})"
        if pct := match.group("pct"):
            citation += f" pct. {pct})"

        law = match.group("law")
        if law:
            normalized_law = (
                "CPP"
                if law.casefold() in {"cpp", "cod de procedură penală"}
                else "Cod penal"
            )
            citation += f" {normalized_law}"
        citations.setdefault(citation, None)
    return tuple(citations)


def parse_decision_pdf(
    pdf_bytes: bytes, source_url: str, fetched_at: date
) -> CaseDocument:
    _ = fetched_at
    if not pdf_bytes:
        raise ParseError("PDF content is empty")
    if not pdf_bytes.startswith(b"%PDF-"):
        raise ParseError("PDF content does not start with the PDF signature")

    try:
        reader = PdfReader(io.BytesIO(pdf_bytes))
        page_texts = [page.extract_text() or "" for page in reader.pages]
    except (PdfReadError, PdfStreamError, ValueError, EOFError) as exc:
        raise ParseError("Unable to decode PDF content") from exc

    if not any(page_text.strip() for page_text in page_texts):
        raise ParseError("PDF contains no extractable text")

    formatted_pages: list[str] = []
    for page_number, page_text in enumerate(page_texts, start=1):
        normalized_text = page_text.replace("\r\n", "\n").replace("\r", "\n")
        normalized_text = re.sub(r"[ \t]+\n", "\n", normalized_text)
        normalized_text = re.sub(r"\n[ \t]*\n(?:[ \t]*\n)+", "\n\n", normalized_text)
        formatted_pages.append(f"[PAGE {page_number}]\n{normalized_text.strip()}")
    full_text = "\n\n".join(formatted_pages)

    docket_match = _DOCKET_LABEL_PATTERN.search(full_text) or _DOCKET_PATTERN.search(
        full_text
    )
    if docket_match is None:
        raise ParseError("PDF does not contain a docket number")
    docket_number = (
        docket_match.group(1)
        if docket_match.lastindex is not None
        else docket_match.group()
    )

    lowered_text = full_text.casefold()
    chamber = (
        Chamber.PENAL
        if any(
            indicator in lowered_text
            for indicator in ("cod penal", "cpp", "cauza penală", "colegiul penal")
        )
        else Chamber.UNKNOWN
    )
    if re.search(
        r"\b(?:inadmisibil(?:itatea)?|decizie\s+de\s+inadmisibilitate)\b",
        lowered_text,
    ):
        decision_kind = DecisionKind.ADMISSIBILITY
    elif re.search(
        r"\b(?:admite\s+recursul|casează\s+(?:decizia|hotărârea)|"
        r"casarea\s+(?:deciziei|hotărârii))\b",
        lowered_text,
    ):
        decision_kind = DecisionKind.MERITS_CASSATION
    else:
        decision_kind = DecisionKind.UNKNOWN

    content_sha256 = hashlib.sha256(pdf_bytes).hexdigest()
    return CaseDocument.model_validate(
        {
            "doc_id": f"csj-{content_sha256[:16]}",
            "docket_number": docket_number,
            "decision_date": _extract_decision_date(full_text),
            "chamber": chamber,
            "decision_kind": decision_kind,
            "cited_articles": _extract_cited_articles(full_text),
            "source_url": source_url,
            "content_sha256": content_sha256,
            "full_text": full_text,
        }
    )
