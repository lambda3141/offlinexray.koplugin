---
name: epub-xray
description: >-
  Generate a spoiler-gated KOReader Offline X-Ray cache (xray_cache.json) from a DRM-free EPUB using Python stdlib scripts and sequential isolated subagents. Use ONLY when explicitly invoked via /epub-xray.
disable-model-invocation: true
argument-hint: "<path/to/Book.epub> [--book-type auto|fiction|non_fiction] [--work-dir <dir>] [--output <xray_cache.json>]"
---

# EPUB X-Ray Generator (Claude Code)

Generates a preloaded, repagination-proof `<BookStem>.sdr/xray_cache.json` for KOReader's `offlinexray.koplugin` using the shared scripts in `scripts/` and sequential isolated subagents (no external API keys).

Run all commands from the `epub-xray/` directory.

## Stage 1: Parse EPUB (or Resume Existing Checkpoint)

1. Check if the user passed `--work-dir`, or check `work/*/book_meta.json` for an existing workspace whose `epub_path` matches the requested `.epub` and already contains `manifest.json` and `batches_index.json`.
   - If a valid checkpoint exists (and the user did not ask for a fresh re-parse), **skip `parse_epub.py`** so `manifest.json` and `completed_batches` are preserved.
2. Otherwise, run via `Bash`:
   ```bash
   python scripts/parse_epub.py "<epub_path>" [--work-dir "<work_dir>"] [--book-type auto|fiction|non_fiction]
   ```
3. Read `<work_dir>/book_meta.json`, `<work_dir>/batches_index.json`, and `<work_dir>/manifest.json`.
   - Pick `prompts/batch_nonfiction.md` if `book_meta.book_type == "non_fiction"`, else `prompts/batch_fiction.md`.
   - Collect `completed_batches` from `manifest.json` and filter `batches_index.json` to only unfinished batches.

## Stage 2: Sequential Spoiler-Isolated Batch Extraction

Process unfinished batches **strictly one at a time in order** (never in parallel, so later batches never outrun `manifest.json` and each batch stays isolated):

For each unfinished batch `XX` in `batches_index.json`:
1. Launch a **fresh isolated `Agent` (or `Task`) subagent** with instructions from `prompts/batch_fiction.md` (or `prompts/batch_nonfiction.md`).
   - Pass ONLY `<work_dir>/manifest.json` and `<work_dir>/batches/batch_<XX>.txt` as allowed input files, plus the output path `<work_dir>/deltas/delta_<XX>.json`.
   - Explicitly forbid reading any other `batch_*.txt`, `chapters/*.txt`, `deltas/*.json`, `draft_entities.json`, or using outside plot knowledge for fictional entities.
   - Enforce: `chapter_index` + `chapter_pct` only (zero `page`/`page_hint`/`sort_order`), verbatim `=== CHAPTER {idx}: {title} ===` titles in `timeline[].chapter`, `expanded` + `definition` + `description` on `terms[]`, `biography` on `historical_figures[]`, `change` on non-initial `states[]`, and strict spoiler-safe canonical naming.
2. Once the subagent finishes and `<work_dir>/deltas/delta_<XX>.json` exists, run via `Bash`:
   ```bash
   python scripts/merge_delta.py --work-dir "<work_dir>" --delta "<work_dir>/deltas/delta_<XX>.json" --batch-id "<XX>"
   ```
3. Only after `merge_delta.py` succeeds and updates `manifest.json`, proceed to batch `XX + 1`.

## Stage 3: Global Consolidation & Spoiler Audit

Once all batches are in `manifest.json["completed_batches"]`, launch **1 `Agent` (or `Task`) subagent** following `prompts/consolidate_audit.md`:
- Inputs: `<work_dir>/book_meta.json`, `<work_dir>/toc.json`, `<work_dir>/draft_entities.json`.
- Output: `<work_dir>/consolidation_patch.json`.
- Verifies earliest spoiler-safe `keep_name` on merges, gates revealed aliases via `reveal_aliases` / `alias_visible_from`, audits early descriptions for future leaks, builds `links[]`, and fills `author_info`.

## Stage 4: Build & Validate Final Cache

Run via `Bash`:
```bash
python scripts/build_cache.py --work-dir "<work_dir>" --patch "<work_dir>/consolidation_patch.json" [--output "<output_path>"] --model "Claude"
python scripts/validate_cache.py "<output_xray_cache_json>" --toc "<work_dir>/toc.json"
```

If `validate_cache.py` reports errors, inspect the errors, fix `consolidation_patch.json` (or the offending entry), and re-run `build_cache.py` + `validate_cache.py` until exit code is `0`.

## Final Output

Report:
- Path to `<BookStem>.sdr/xray_cache.json` (default: `output/<BookStem>.sdr/xray_cache.json`)
- Any warnings from `book_meta.json` or `validate_cache.py`
- Sidecar copy instruction: place `<BookStem>.sdr/xray_cache.json` next to `<BookStem>.epub` on the Kindle.
