---
name: epub-xray
description: >-
  Generates a spoiler-gated KOReader Offline X-Ray cache (xray_cache.json) from a DRM-free EPUB using sequential isolated agents via run_workflow. Use ONLY when the user explicitly invokes /epub-xray or names epub-xray. Never trigger automatically.
---

# EPUB X-Ray Generator (Antigravity)

Generates a preloaded, repagination-proof `<BookStem>.sdr/xray_cache.json` for `offlinexray.koplugin` in KOReader using Antigravity's `run_workflow` engine (zero external API keys).

## Inputs

Collect from the user's request (ask only if `epub_path` is missing):
- `epub_path` (required): Path to the DRM-free `.epub` file (for example, in `epub-xray/inbox/`). If the user passes a bare filename (e.g. `Dune.epub`), resolve it inside `epub-xray/inbox/` first.
- `book_type` (optional, default `"auto"`): `"auto"`, `"fiction"`, or `"non_fiction"`.
- `work_dir` (optional): Custom intermediate work directory (defaults to `epub-xray/work/<book_slug>`).
- `output_path` (optional): Custom output `xray_cache.json` path (defaults to `epub-xray/output/<BookStem>.sdr/xray_cache.json`).
- `model` (optional): Model tier for workflow subagents (`"inherit"`, `"flash_lite"`, `"flash"`, `"pro"`). Leave omitted to inherit the active model unless the user asks for a lighter tier.

## Execution

Launch the workflow script using `run_workflow`:

- `ScriptPath`: `<repo_root>/epub-xray/workflows/run_epub_xray.py`
- `Cwd`: `<repo_root>/epub-xray`
- `Description`: `Generate Offline X-Ray cache for <BookName>`
- `Args`:
  ```json
  {
    "epub_path": "<resolved epub_path>",
    "book_type": "auto"
  }
  ```
  Include `work_dir`, `output_path`, and `model` in `Args` only when specified.

What `run_epub_xray.py` executes automatically:
1. **Stage 1 (`scripts/parse_epub.py`)**: Extracts OPF metadata, CREngine-ordered 1-based TOC, `#fragment`-split chapters, `[PCT X.XX]` markers, and 15k-25k word batches (or resumes an existing checkpoint if `manifest.json` and `batches_index.json` already exist).
2. **Stage 2 (`pipeline` + `scripts/merge_delta.py`)**: Runs one fresh isolated `agent()` per unfinished batch strictly sequentially (`manifest.json` + `batch_XX.txt` only), writing `deltas/delta_XX.json` and merging it into `manifest.json` after each batch.
3. **Stage 3 (Consolidation & Spoiler Audit)**: Runs one `agent()` pass over `draft_entities.json` to write `consolidation_patch.json` (deduplicating aliases with strict spoiler-safe naming, cross-linking, auditing early descriptions, and filling `author_info`).
4. **Stage 4 (`scripts/build_cache.py` + `scripts/validate_cache.py`)**: Builds `<BookStem>.sdr/xray_cache.json` with mention-weighted `sort_order` and validates all KOReader invariants.

## Reporting Results

When `run_workflow` completes:
- Report the exact generated path (`output/<BookStem>.sdr/xray_cache.json` or the custom `output_path`).
- Surface any warnings from `book_meta.json` (such as a missing TOC) or `validate_cache.py`.
- Remind the user to copy `<BookStem>.sdr/xray_cache.json` into the same folder as `<BookStem>.epub` on their e-reader (for example `/mnt/us/documents/<BookStem>.sdr/xray_cache.json`).
