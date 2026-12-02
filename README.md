# Offline X-Ray (`offlinexray.koplugin`)

An offline-only KOReader X-Ray plugin fork of [ultimatejimmy/xray.koplugin](https://github.com/ultimatejimmy/xray.koplugin), bundled with a zero-API Python + agent pipeline (`epub-xray/`) for pre-generating spoiler-gated `xray_cache.json` sidecars from DRM-free EPUBs.

## What Changed in This Fork

- **100% offline UX:** Removes API key setup, the startup welcome wizard, Fetch / Update / Pre-generate / Rebuild / AI settings menus, weekly OTA updater checks, and dead Fetch buttons (replaced with clean offline notices).
- **Non-collision plugin ID:** Installed as `offlinexray.koplugin` (`Offline X-Ray`), while keeping sidecar cache filenames (`<BookStem>.sdr/xray_cache.json` and `xray_cache.lua`) fully compatible.
- **Non-fiction fix:** Expands `hasXRayData()` and `showQuickXRayMenu()` so non-fiction books with 0 characters (terms, locations, historical figures, timeline, or author info only) open normally.
- **All offline features preserved:** In-book **Tools -> X-Ray**, Dispatcher/gesture bindings, tap-word and highlight popups, repagination-proof Spoiler-Free Mode (`chapter_index` + `chapter_pct`), Story Arcs, Linked Entries, Find Mentions, Entity Underlining, Images & Maps gallery, and Unit Converter.

## Installing the KOReader Plugin

1. Copy this folder into your KOReader `plugins/` directory as `offlinexray.koplugin` (for example `/mnt/us/koreader/plugins/offlinexray.koplugin/` on Kindle; you can omit `.git/` and `epub-xray/` when copying to the device).
2. Restart KOReader.
3. Place a generated `xray_cache.json` in the book's sidecar folder:

```text
/mnt/us/documents/Dune.epub
/mnt/us/documents/Dune.sdr/xray_cache.json
```

4. Open the book in KOReader and open **Tools -> X-Ray**.

## Generating `xray_cache.json` Without API Keys (`epub-xray/`)

See [`epub-xray/README.md`](./epub-xray/README.md) for full setup and usage with Antigravity (`/epub-xray`) or Claude Code (`/epub-xray`).

The generator uses Python 3 standard library only (`epub-xray/scripts/`) to mirror CREngine depth-first TOC ordering, slice `#fragment` multi-chapter XHTML files, inject `[PCT 0.00..1.00]` markers, run sequential spoiler-isolated extraction batches, consolidate aliases with strict spoiler-safe canonical naming, compute mention/role-weighted `sort_order`, and validate the output against `xray_cachemanager.lua` and `xray_horizon.lua`.

## Credits & License

Forked from [ultimatejimmy/xray.koplugin](https://github.com/ultimatejimmy/xray.koplugin). See [`LICENSE`](./LICENSE).
