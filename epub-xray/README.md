# epub-xray & Offline X-Ray for KOReader

Generate preloaded, spoiler-gated KOReader X-Ray caches (`xray_cache.json`) from DRM-free `.epub` books using Antigravity or Claude Code — **zero external API keys required**.

## Setup

- **Python:** Python 3.8+ (uses Python standard library only; no `pip install` needed).
- **Books:** DRM-free `.epub` files (drop them in `inbox/` or pass any path).
- **KOReader Plugin:** Install `offlinexray.koplugin` (sibling folder in this repo) to your Kindle's KOReader plugins directory:
  - Copy `../offlinexray.koplugin/` to `/mnt/us/koreader/plugins/offlinexray.koplugin/` over USB (or SSH/LocalSend).
  - `offlinexray.koplugin` disables API key menus, welcome wizards, and dead online Fetch buttons while keeping all local X-Ray features (Characters, Locations, Terms, Historical Figures, Timeline, Story Arcs, Spoiler-Free Mode, Find Mentions, Entity Underlines, Tap-Word Lookup, Images & Maps).
  - It fixes the non-fiction guard so books with 0 characters (terms/timeline only) open normally.

## Running the Generator

### Option 1: Antigravity (`/epub-xray`)

Invoke the manual skill explicitly:

```text
/epub-xray inbox/Dune.epub
```

This triggers `workflows/run_epub_xray.py` via `run_workflow`, which parses the EPUB, runs sequential spoiler-isolated batch agents, runs the consolidation/spoiler-audit agent, builds `<BookStem>.sdr/xray_cache.json`, and validates it. If interrupted, re-running resumes from `manifest.json`'s `completed_batches`.

### Option 2: Claude Code (`/epub-xray`)

From the `epub-xray/` directory, run:

```text
/epub-xray inbox/Dune.epub
```

The Claude Code skill (`.claude/skills/epub-xray/SKILL.md`) runs the same `scripts/*.py` helpers and sequential isolated `Agent`/`Task` subagents with checkpoint resume.

### Shared CLI Pipeline (Reference)

1. `python scripts/parse_epub.py <epub_path> [--work-dir <dir>] [--book-type auto|fiction|non_fiction] [--target-words 20000] [--max-words 25000]`
2. `python scripts/merge_delta.py --work-dir <dir> --delta <deltas/delta_XX.json> [--batch-id <XX>]`
3. `python scripts/build_cache.py --work-dir <dir> [--patch <consolidation_patch.json>] [--output <xray_cache.json>] [--model <name>]`
4. `python scripts/validate_cache.py <xray_cache.json> [--toc <toc.json>]`

## Installing the Cache on Kindle

Generated caches default to:

```text
epub-xray/output/<BookStem>.sdr/xray_cache.json
```

Copy `<BookStem>.sdr/xray_cache.json` alongside `<BookStem>.epub` in your Kindle's books directory (matching KOReader's `document_metadata_folder = "doc"` setting):

```text
/mnt/us/documents/Dune.epub
/mnt/us/documents/Dune.sdr/xray_cache.json
```

Keep the `.sdr` folder name identical to the `.epub` filename stem. Open the book in KOReader and launch **Tools → X-Ray**.
