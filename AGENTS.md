# AGENTS.md — Repository Guardrails for `csj_rag`

## Role & Scope
- Keep changes tightly scoped to the requested files and task.
- Prefer explicit contracts and pure functions over clever metaprogramming or hidden side effects.
- Do not modify `src/csj_rag/schemas.py` unless explicitly requested or needed to fix a verified bug.

## Typing, Contracts & Error Handling
- Target Python 3.12+ with strict `pyright` compliance (`typeCheckingMode = "strict"`).
- Use Pydantic v2 models (`ConfigDict(extra="forbid", frozen=True)` where appropriate) for data crossing module boundaries.
- Never use bare `except:` or swallow exceptions silently; always log context or raise a typed error using `from exc`.
- Never mix blocking I/O inside `async def` functions.

## Domain Rules (Moldova CSJ Precedent RAG)
- Never invent docket numbers, dates, statutory articles, chambers, or quotes not present in the source artifact.
- Preserve Romanian diacritics (`ă`, `â`, `î`, `ș`, `ț`) and page/section provenance (`[PAGE N]`).
- Separate network fetching and disk persistence (`fetcher.py`) from pure parsing (`parser.py`).

## Verification Gates
- Run all three checks before finishing any code task:
  - `uv run python -m pytest`
  - `uv run pyright`
  - `uv run ruff check .`
- Add or update `pytest` fixtures/tests for new schemas, parsers, or retrieval logic.
- Report exact diffs, commands run, and any remaining failures or caveats.