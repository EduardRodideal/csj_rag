# CSJ Precedent RAG

This repository is the ingestion and data-model foundation for a retrieval-augmented
system over Moldovan Supreme Court of Justice (CSJ) decisions. It can fetch a decision
PDF, keep a content-addressed copy, record fetch attempts, extract text and basic
metadata, and represent documents and future precedent results with validated models.

The current code is **not yet a complete RAG application**: there is no index or
database, chunking/retrieval implementation, query interface, or generated legal
analysis. The models for chunks, citations, and analysis define data contracts only.

## What it does today

### Fetching (`csj_rag.ingest.fetcher`)

`fetch_decision_pdf(url, raw_dir, log_path, ...)` makes a synchronous HTTP request
using `httpx.Client`. It sends a project User-Agent, uses a 20-second timeout, applies
a process-wide minimum delay between requests (one second by default), and retries
HTTP 429, 5xx, and transport failures (three retries by default).

Every HTTP response attempt is appended as a JSON line to the requested log file.
Transport failures are also logged with the URL, attempt number, time, and error
before they are retried or raised. Parent directories are created as needed.

The response body is SHA-256 hashed. A successful response is considered a PDF only
when its bytes start with `%PDF-`. PDF bytes are saved as
`<raw_dir>/<sha256>.pdf`; an existing file at that content-addressed path is reused.
Successful non-PDF responses are logged and returned with `is_pdf=False` and
`raw_path=None`. HTTP errors are logged; 429 and 5xx responses are retried up to the
limit, and remaining HTTP errors are raised.
The default log location used by callers can be
`data/processed/fetch_log.jsonl`; paths are supplied by the caller rather than
hard-coded.

The returned frozen `FetchRecord` contains the URL, HTTP status, UTC fetch time,
content hash, optional raw PDF path, and PDF flag.

### Parsing (`csj_rag.ingest.parser`)

`parse_decision_pdf(pdf_bytes, source_url, fetched_at)` is an offline parser: it
doesn't make network requests or write files. It uses `pypdf` to extract each page,
retains page boundaries in `full_text` with markers such as `[PAGE 1]`, and preserves
Romanian text. It derives a document ID and SHA-256 hash from the original PDF bytes.

The parser attempts conservative extraction of a docket number, decision date,
chamber, decision kind, and cited articles. It uses `UNKNOWN` for uncertain chamber
or decision-kind values and raises `ParseError` for empty, invalid, unreadable,
image-only, or docketless PDFs. It does not OCR scanned documents. The `fetched_at`
argument is currently not stored in `CaseDocument`; the decision date is taken from
the document text when identifiable.

### Data contracts (`csj_rag.schemas`)

The Pydantic v2 models are frozen and reject extra fields:

- `CaseDocument`: source URL, docket and decision metadata, extracted text, and
  content hash.
- `CaseChunk`: a document-linked text chunk with section and index fields.
- `PrecedentCitation`: a document/chunk reference with a supporting quote.
- `PrecedentAnalysis`: a query summary, abstention information, matches, and
  procedural caveats.

Only `CaseDocument` is currently produced by the parser. The project does not yet
create `CaseChunk` instances or retrieve citations to populate `PrecedentAnalysis`.

## Typical ingestion flow

Callers supply a decision URL, fetch its PDF, then pass the saved bytes to the parser:

```python
from pathlib import Path

from csj_rag.ingest.fetcher import fetch_decision_pdf
from csj_rag.ingest.parser import parse_decision_pdf

record = fetch_decision_pdf(
    url=decision_url,
    raw_dir=Path("data/raw"),
    log_path=Path("data/processed/fetch_log.jsonl"),
)
if not record.is_pdf or record.raw_path is None:
    raise ValueError(f"Response was not a PDF: {record.url}")

document = parse_decision_pdf(
    record.raw_path.read_bytes(),
    source_url=record.url,
    fetched_at=record.fetched_at.date(),
)
```

`decision_url` is supplied by the caller; there is no index-page crawler or
URL-discovery workflow in the current implementation.

## Project layout

```text
src/csj_rag/
  schemas.py             Pydantic data contracts
  ingest/
    fetcher.py           Rate-limited HTTP fetching and fetch log
    parser.py            Offline PDF text and metadata extraction
tests/
  test_fetcher.py        MockTransport-based fetcher tests
  test_parser.py         Parser tests using a sample PDF
  test_schemas.py        Model validation and immutability tests
  fixtures/              Sample CSJ HTML/PDF artifacts
data/
  raw/                   Intended location for content-addressed PDFs
  processed/             Intended location for JSONL fetch logs
```

## Development

The project requires Python 3.15 or newer. Install the project and development
dependencies with `uv sync`, then run:

```powershell
uv run python -m pytest
uv run ruff check .
uv run pyright
```

Fetcher tests use `httpx.MockTransport`; they do not contact the live CSJ website.