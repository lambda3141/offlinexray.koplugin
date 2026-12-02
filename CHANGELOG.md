# Changelog

All notable changes to `offlinexray.koplugin` and the bundled `epub-xray` generator are documented in this file.

## [1.0.0] - 2026-12-02

### Added
- **Offline-only KOReader plugin (`offlinexray.koplugin`)**: Clean offline fork of `ultimatejimmy/xray.koplugin` with plugin ID `offlinexray` (`Offline X-Ray`) and full compatibility with `<BookStem>.sdr/xray_cache.json` sidecars.
- **Zero-API EPUB X-Ray generator (`epub-xray/`)**: Python 3 standard-library pipeline (`parse_epub.py`, `merge_delta.py`, `build_cache.py`, `validate_cache.py`), fiction/non-fiction/consolidation prompts, Antigravity `run_workflow` automation + skill, and Claude Code skill.
- **Release packaging**: Automated GitHub Releases attaching ready-to-unzip `offlinexray.koplugin.zip` (for KOReader `plugins/`) and `epub-xray.zip` (for generating caches on desktop).

### Changed
- Removed API key setup, AI settings, startup welcome wizard, Fetch / Update / Pre-generate / Rebuild / Series AI fetch menus, weekly OTA update checks, and dead Fetch buttons (replaced with offline notices).

### Fixed
- Expanded `hasXRayData()` and `showQuickXRayMenu()` in `xray_ui.lua` so non-fiction books with 0 characters (terms, locations, historical figures, timeline, or author info only) open normally.
