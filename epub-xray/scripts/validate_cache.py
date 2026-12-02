#!/usr/bin/env python3
"""Stage 4 validator: Enforce KOReader xray_cache.json schema, spoiler-gating, and size limits.

Python 3 standard library only.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from xray_common import ENTITY_CATEGORIES, MAX_JSON_CACHE_BYTES, gate_sort_key


def _is_strict_int(val: Any) -> bool:
    return isinstance(val, int) and not isinstance(val, bool)


def _check_gate_no_page(
    gate: Any, label: str, errors: list[str]
) -> None:
    if not isinstance(gate, dict):
        errors.append(f"{label}: expected object gate, got {type(gate).__name__}")
        return
    if "page" in gate:
        errors.append(f"{label}: forbidden 'page' field present on position gate")
    if "page_hint" in gate:
        errors.append(f"{label}: forbidden 'page_hint' field present on position gate")
    if "chapter_index" in gate and gate["chapter_index"] is not None:
        if not _is_strict_int(gate["chapter_index"]) or gate["chapter_index"] < 1:
            errors.append(f"{label}: chapter_index must be a positive integer")
    if "chapter_pct" in gate and gate["chapter_pct"] is not None:
        pct = gate["chapter_pct"]
        if isinstance(pct, bool) or not isinstance(pct, (int, float)) or pct < 0.0 or pct > 1.0:
            errors.append(f"{label}: chapter_pct must be a number in [0.0, 1.0]")


def validate_cache_data(
    cache: Any,
    size_bytes: int,
    toc_entries: list[dict[str, Any]] | None = None,
) -> tuple[list[str], list[str]]:
    """Validate decoded cache dict and return (errors, warnings)."""
    errors: list[str] = []
    warnings: list[str] = []

    if size_bytes >= MAX_JSON_CACHE_BYTES:
        errors.append(
            f"Cache size {size_bytes} bytes meets or exceeds 5 MB limit ({MAX_JSON_CACHE_BYTES} bytes)"
        )

    if not isinstance(cache, dict):
        errors.append("Root JSON value must be an object")
        return errors, warnings

    if cache.get("schema_version") != "1.0":
        errors.append(
            f"schema_version must be '1.0', got {cache.get('schema_version')!r}"
        )

    if cache.get("prevent_overwrite") is not True:
        errors.append(
            f"prevent_overwrite must be boolean true, got {cache.get('prevent_overwrite')!r}"
        )

    if cache.get("read_only") is not False:
        errors.append(
            f"read_only must be boolean false, got {cache.get('read_only')!r}"
        )

    for cat in ENTITY_CATEGORIES:
        entries = cache.get(cat)
        if not isinstance(entries, list):
            errors.append(f"{cat}: must be a list")
            continue

        for idx, ent in enumerate(entries):
            prefix = f"{cat}[{idx}]"
            if not isinstance(ent, dict):
                errors.append(f"{prefix}: entry must be an object")
                continue

            name = ent.get("name")
            if not isinstance(name, str) or not name.strip():
                errors.append(f"{prefix}: missing or empty 'name'")
                name_str = ""
            else:
                name_str = name.strip()
                prefix = f"{cat}[{idx}] ({name_str})"

            if ent.get("source") != "external":
                errors.append(f"{prefix}: source must be 'external', got {ent.get('source')!r}")

            if cat in ("characters", "historical_figures"):
                so = ent.get("sort_order")
                if not _is_strict_int(so):
                    errors.append(f"{prefix}: sort_order must be an integer, got {so!r}")

            if cat == "historical_figures":
                bio = ent.get("biography")
                if not isinstance(bio, str) or not bio.strip():
                    errors.append(f"{prefix}: historical_figures entry must have non-empty 'biography'")
                elif len(bio) > 450:
                    warnings.append(f"{prefix}: biography exceeds 450 chars ({len(bio)} chars)")

            if cat == "terms":
                exp = ent.get("expanded")
                defn = ent.get("definition")
                desc = ent.get("description")
                if not isinstance(exp, str) or not exp.strip():
                    errors.append(f"{prefix}: term must have non-empty 'expanded'")
                if not isinstance(defn, str) or not defn.strip():
                    errors.append(f"{prefix}: term must have non-empty 'definition'")
                elif len(defn) > 450:
                    warnings.append(f"{prefix}: definition exceeds 450 chars ({len(defn)} chars)")
                if not isinstance(desc, str) or not desc.strip():
                    errors.append(f"{prefix}: term must have non-empty 'description' mirror")

            if cat != "terms":
                desc = ent.get("description")
                if isinstance(desc, str) and len(desc) > 450:
                    warnings.append(f"{prefix}: description exceeds 450 chars ({len(desc)} chars)")

            if "visible_from" in ent and ent["visible_from"] is not None:
                _check_gate_no_page(ent["visible_from"], f"{prefix}.visible_from", errors)

            # Aliases & alias_visible_from checks
            aliases = ent.get("aliases")
            if aliases is not None and not isinstance(aliases, list):
                errors.append(f"{prefix}: aliases must be a list")
                alias_lowers: set[str] = set()
            else:
                alias_lowers = {
                    a.strip().lower()
                    for a in (aliases or [])
                    if isinstance(a, str) and a.strip()
                }

            avf = ent.get("alias_visible_from")
            if avf is not None:
                if not isinstance(avf, dict):
                    errors.append(f"{prefix}: alias_visible_from must be an object")
                else:
                    vf_key = gate_sort_key(ent.get("visible_from"))
                    for ak, agate in avf.items():
                        if not isinstance(ak, str):
                            errors.append(f"{prefix}.alias_visible_from: key must be string")
                            continue
                        if ak != ak.lower():
                            errors.append(
                                f"{prefix}.alias_visible_from[{ak!r}]: key must be lowercase"
                            )
                        _check_gate_no_page(
                            agate, f"{prefix}.alias_visible_from[{ak!r}]", errors
                        )
                        if ak.lower() not in alias_lowers:
                            errors.append(
                                f"{prefix}.alias_visible_from[{ak!r}]: gated alias missing from aliases[]"
                            )
                        # Strict spoiler-gated naming check
                        if name_str and ak.lower() == name_str.lower():
                            if isinstance(agate, dict) and gate_sort_key(agate) > vf_key:
                                errors.append(
                                    f"{prefix}: canonical name {name_str!r} is gated in "
                                    f"alias_visible_from later than visible_from (spoiler leak)"
                                )

            # States checks
            states = ent.get("states")
            if states is not None:
                if not isinstance(states, list):
                    errors.append(f"{prefix}: states must be a list")
                else:
                    for s_idx, st in enumerate(states):
                        s_label = f"{prefix}.states[{s_idx}]"
                        _check_gate_no_page(st, s_label, errors)
                        if isinstance(st, dict):
                            sdesc = st.get("description")
                            if isinstance(sdesc, str) and len(sdesc) > 450:
                                warnings.append(
                                    f"{s_label}: description exceeds 450 chars ({len(sdesc)} chars)"
                                )
                            if s_idx >= 1:
                                chg = st.get("change")
                                if not isinstance(chg, str) or not chg.strip() or chg.strip() == "---":
                                    warnings.append(
                                        f"{s_label}: non-initial state missing 'change' summary"
                                    )

            # Links checks
            links = ent.get("links")
            if links is not None:
                if not isinstance(links, list):
                    errors.append(f"{prefix}: links must be a list")
                else:
                    for l_idx, lk in enumerate(links):
                        if isinstance(lk, dict) and "visible_from" in lk and lk["visible_from"] is not None:
                            _check_gate_no_page(
                                lk["visible_from"], f"{prefix}.links[{l_idx}].visible_from", errors
                            )

    # Timeline checks
    timeline = cache.get("timeline")
    if not isinstance(timeline, list):
        errors.append("timeline: must be a list")
    else:
        toc_titles: set[str] | None = None
        if toc_entries is not None:
            toc_titles = {
                str(e.get("title", "")) for e in toc_entries if isinstance(e, dict)
            }

        for idx, ev in enumerate(timeline):
            t_prefix = f"timeline[{idx}]"
            if not isinstance(ev, dict):
                errors.append(f"{t_prefix}: entry must be an object")
                continue
            if ev.get("source") != "external":
                errors.append(f"{t_prefix}: source must be 'external', got {ev.get('source')!r}")
            if "page" in ev or "page_hint" in ev:
                errors.append(f"{t_prefix}: forbidden 'page'/'page_hint' field on timeline entry")
            ch_title = ev.get("chapter")
            if not isinstance(ch_title, str) or not ch_title:
                errors.append(f"{t_prefix}: missing 'chapter' title")
            elif toc_titles is not None and ch_title not in toc_titles:
                errors.append(
                    f"{t_prefix}: chapter {ch_title!r} does not match toc.json verbatim"
                )

    return errors, warnings


def validate_cache_file(
    cache_path: str | Path, toc_path: str | Path | None = None
) -> dict[str, Any]:
    cpath = Path(cache_path).resolve()
    if not cpath.is_file():
        return {
            "valid": False,
            "file": str(cpath),
            "size_bytes": 0,
            "counts": {},
            "errors": [f"Cache file not found: {cpath}"],
            "warnings": [],
        }

    raw = cpath.read_bytes()
    size_bytes = len(raw)

    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        return {
            "valid": False,
            "file": str(cpath),
            "size_bytes": size_bytes,
            "counts": {},
            "errors": [f"Invalid UTF-8 encoding: {exc}"],
            "warnings": [],
        }

    try:
        cache = json.loads(text)
    except json.JSONDecodeError as exc:
        return {
            "valid": False,
            "file": str(cpath),
            "size_bytes": size_bytes,
            "counts": {},
            "errors": [f"Invalid JSON: {exc}"],
            "warnings": [],
        }

    toc_entries: list[dict[str, Any]] | None = None
    if toc_path is not None:
        tpath = Path(toc_path).resolve()
        if not tpath.is_file():
            return {
                "valid": False,
                "file": str(cpath),
                "size_bytes": size_bytes,
                "counts": {},
                "errors": [f"TOC file not found: {tpath}"],
                "warnings": [],
            }
        toc_entries = json.loads(tpath.read_text(encoding="utf-8"))

    errors, warnings = validate_cache_data(cache, size_bytes, toc_entries)
    counts = {}
    if isinstance(cache, dict):
        for key in (*ENTITY_CATEGORIES, "timeline"):
            val = cache.get(key)
            counts[key] = len(val) if isinstance(val, list) else 0

    return {
        "valid": len(errors) == 0,
        "file": str(cpath),
        "size_bytes": size_bytes,
        "counts": counts,
        "errors": errors,
        "warnings": warnings,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Validate xray_cache.json against KOReader X-Ray schema and invariants."
    )
    parser.add_argument("cache_json", help="Path to xray_cache.json")
    parser.add_argument("--toc", default=None, help="Optional path to toc.json for verbatim chapter checks")
    args = parser.parse_args(argv)

    report = validate_cache_file(args.cache_json, args.toc)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["valid"] else 1


if __name__ == "__main__":
    sys.exit(main())
