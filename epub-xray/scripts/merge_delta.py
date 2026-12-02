#!/usr/bin/env python3
"""Stage 2 checkpoint: Idempotently merge a batch delta_XX.json into draft_entities.json
and regenerate compact manifest.json.

Python 3 standard library only.
"""

from __future__ import annotations

import argparse
import copy
import json
import re
import sys
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from xray_common import (
    ENTITY_CATEGORIES,
    build_manifest,
    clean_links,
    earlier_gate,
    ensure_term_fields,
    gate_sort_key,
    load_json,
    normalize_aliases_and_gates,
    normalize_entity_common,
    resolve_toc_title,
    write_json,
)


def _infer_batch_id(delta_path: Path, delta_data: dict[str, Any], cli_batch_id: str | None) -> str:
    if cli_batch_id is not None and str(cli_batch_id).strip():
        return str(cli_batch_id).strip()
    raw = delta_data.get("batch_id")
    if raw is not None and str(raw).strip():
        return str(raw).strip()
    m = re.search(r"delta_([A-Za-z0-9_-]+)\.json$", delta_path.name)
    if m:
        return m.group(1)
    raise ValueError("Could not determine batch_id (provide --batch-id or delta.batch_id)")


def _find_matching_entity(
    existing_list: list[dict[str, Any]], incoming: dict[str, Any]
) -> int | None:
    inc_name = incoming["name"].lower()
    inc_aliases = {a.lower() for a in incoming.get("aliases", []) if isinstance(a, str)}

    # Pass 1: Exact canonical name match
    for idx, ent in enumerate(existing_list):
        if ent.get("name", "").lower() == inc_name:
            return idx

    # Pass 2: Incoming canonical name is an existing alias, or existing canonical name is an incoming alias
    for idx, ent in enumerate(existing_list):
        ent_name = ent.get("name", "").lower()
        ent_aliases = {a.lower() for a in ent.get("aliases", []) if isinstance(a, str)}
        if inc_name in ent_aliases or ent_name in inc_aliases:
            return idx

    return None


def _state_dedup_key(state: dict[str, Any]) -> tuple[Any, ...]:
    return (
        int(state.get("chapter_index") or 0),
        round(float(state.get("chapter_pct") or 0.0), 4),
        str(state.get("role") or "").strip(),
        str(state.get("status") or "").strip(),
        str(state.get("change") or "").strip(),
        str(state.get("description") or "").strip(),
    )


def _merge_states(
    existing_states: list[dict[str, Any]], incoming_states: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    merged: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for st in list(existing_states or []) + list(incoming_states or []):
        if not isinstance(st, dict):
            continue
        k = _state_dedup_key(st)
        if k not in seen:
            seen.add(k)
            merged.append(copy.deepcopy(st))
    merged.sort(key=gate_sort_key)
    return merged


def _merge_entity(
    existing: dict[str, Any], incoming: dict[str, Any], category: str
) -> dict[str, Any]:
    """Merge incoming normalized entity into existing without overwriting spoiler-safe canonical names."""
    ex = copy.deepcopy(existing)
    inc = copy.deepcopy(incoming)

    ex_vf = ex.get("visible_from")
    inc_vf = inc.get("visible_from")

    # Enforce strict spoiler-gated canonical naming:
    # Never overwrite an earlier (or equal) spoiler-safe canonical name with a later-revealed alias.
    ex_is_earlier_or_equal = gate_sort_key(ex_vf) <= gate_sort_key(inc_vf)
    if ex_vf is None and inc_vf is not None:
        # Existing lacked a gate; keep existing name unless existing was somehow empty
        ex_is_earlier_or_equal = True

    if ex_is_earlier_or_equal or not inc["name"]:
        canonical_name = ex["name"]
        secondary_name = inc["name"]
        secondary_gate = inc_vf if (inc_vf and ex_vf and gate_sort_key(inc_vf) > gate_sort_key(ex_vf)) else None
    else:
        canonical_name = inc["name"]
        secondary_name = ex["name"]
        secondary_gate = ex_vf if (ex_vf and inc_vf and gate_sort_key(ex_vf) > gate_sort_key(inc_vf)) else None
        # Promote earlier intro metadata from incoming
        for field in ("description", "role", "status", "biography", "definition", "expanded"):
            if inc.get(field):
                ex[field] = inc[field]

    ex["name"] = canonical_name
    ex["visible_from"] = earlier_gate(ex_vf, inc_vf)

    # Combine aliases & alias_visible_from
    combined_aliases = list(ex.get("aliases", [])) + list(inc.get("aliases", []))
    if secondary_name and secondary_name.lower() != canonical_name.lower():
        combined_aliases.append(secondary_name)
    # Remove canonical name if it accidentally ended up in aliases
    ex["aliases"] = [
        a for a in combined_aliases
        if isinstance(a, str) and a.strip().lower() != canonical_name.lower()
    ]

    combined_avf: dict[str, dict[str, Any]] = {}
    for src_avf in (ex.get("alias_visible_from"), inc.get("alias_visible_from")):
        if isinstance(src_avf, dict):
            for k, g in src_avf.items():
                lk = k.lower()
                if lk in combined_avf:
                    combined_avf[lk] = earlier_gate(combined_avf[lk], g)  # type: ignore[assignment]
                else:
                    combined_avf[lk] = copy.deepcopy(g)

    if secondary_name and secondary_name.lower() != canonical_name.lower() and secondary_gate is not None:
        skey = secondary_name.lower()
        if skey in combined_avf:
            combined_avf[skey] = earlier_gate(combined_avf[skey], secondary_gate)  # type: ignore[assignment]
        else:
            combined_avf[skey] = copy.deepcopy(secondary_gate)

    ex["alias_visible_from"] = combined_avf

    # Fill missing scalar attributes without clobbering earlier spoiler-safe values
    for field in ("role", "status", "occupation", "gender", "category", "description", "biography", "definition"):
        if not ex.get(field) and inc.get(field):
            ex[field] = inc[field]

    if category == "terms":
        if (not ex.get("expanded") or ex.get("expanded") == ex["name"]) and inc.get("expanded") and inc["expanded"] != inc["name"]:
            ex["expanded"] = inc["expanded"]
        ensure_term_fields(ex)

    ex["states"] = _merge_states(ex.get("states", []), inc.get("states", []))
    ex["links"] = clean_links(list(ex.get("links", [])) + list(inc.get("links", [])))
    normalize_aliases_and_gates(ex)
    ex["source"] = "external"
    return ex


def _batch_sort_key(bid: str) -> tuple[int, Any]:
    if bid.isdigit():
        return (0, int(bid))
    return (1, bid)


def merge_delta(
    work_dir: str | Path,
    delta_path: str | Path,
    batch_id: str | None = None,
) -> dict[str, Any]:
    """Idempotently merge a delta JSON file into draft_entities.json and manifest.json."""
    wdir = Path(work_dir).resolve()
    dpath = Path(delta_path).resolve()

    if not dpath.is_file():
        raise FileNotFoundError(f"Delta JSON not found: {dpath}")

    delta = load_json(dpath)
    if not isinstance(delta, dict):
        raise ValueError(f"Delta JSON root must be an object: {dpath}")

    resolved_batch_id = _infer_batch_id(dpath, delta, batch_id)

    toc_path = wdir / "toc.json"
    toc_entries = load_json(toc_path) if toc_path.is_file() else []

    draft_path = wdir / "draft_entities.json"
    if draft_path.is_file():
        draft = load_json(draft_path)
    else:
        meta_path = wdir / "book_meta.json"
        book_meta = load_json(meta_path) if meta_path.is_file() else {}
        draft = {
            "book_meta": book_meta,
            "completed_batches": [],
            "characters": [],
            "locations": [],
            "terms": [],
            "historical_figures": [],
            "timeline": [],
        }

    for cat in ENTITY_CATEGORIES:
        draft.setdefault(cat, [])
    draft.setdefault("timeline", [])
    draft.setdefault("completed_batches", [])

    added_counts: dict[str, int] = {cat: 0 for cat in ENTITY_CATEGORIES}
    updated_counts: dict[str, int] = {cat: 0 for cat in ENTITY_CATEGORIES}

    for cat in ENTITY_CATEGORIES:
        incoming_list = delta.get(cat) or []
        if not isinstance(incoming_list, list):
            raise ValueError(f"delta.{cat} must be a list")
        existing_list = draft[cat]
        for raw_ent in incoming_list:
            if not isinstance(raw_ent, dict):
                continue
            norm_ent = normalize_entity_common(raw_ent, cat)
            if not norm_ent["name"]:
                continue
            match_idx = _find_matching_entity(existing_list, norm_ent)
            if match_idx is None:
                existing_list.append(norm_ent)
                added_counts[cat] += 1
            else:
                existing_list[match_idx] = _merge_entity(
                    existing_list[match_idx], norm_ent, cat
                )
                updated_counts[cat] += 1

    # Merge timeline events with verbatim TOC validation
    existing_timeline: list[dict[str, Any]] = draft["timeline"]
    seen_tl: set[tuple[int, str, str]] = set()
    cleaned_existing_tl: list[dict[str, Any]] = []
    for ev in existing_timeline:
        if not isinstance(ev, dict):
            continue
        k = (
            int(ev.get("chapter_index") or 0),
            str(ev.get("chapter") or ""),
            str(ev.get("event") or "").strip(),
        )
        if k not in seen_tl:
            seen_tl.add(k)
            cleaned_existing_tl.append(ev)

    timeline_added = 0
    for raw_ev in delta.get("timeline") or []:
        if not isinstance(raw_ev, dict):
            continue
        event_text = str(raw_ev.get("event") or "").strip()
        if not event_text:
            continue
        verbatim_title, ch_idx = resolve_toc_title(
            str(raw_ev.get("chapter") or ""),
            raw_ev.get("chapter_index"),
            toc_entries,
        )
        ev_clean = copy.deepcopy(raw_ev)
        ev_clean.pop("page", None)
        ev_clean.pop("page_hint", None)
        ev_clean["chapter"] = verbatim_title
        ev_clean["chapter_index"] = ch_idx
        ev_clean["event"] = event_text
        ev_clean["source"] = "external"

        k = (ch_idx, verbatim_title, event_text)
        if k not in seen_tl:
            seen_tl.add(k)
            cleaned_existing_tl.append(ev_clean)
            timeline_added += 1

    cleaned_existing_tl.sort(key=lambda e: int(e.get("chapter_index") or 0))
    draft["timeline"] = cleaned_existing_tl

    completed = {str(b) for b in draft.get("completed_batches", [])}
    completed.add(resolved_batch_id)
    draft["completed_batches"] = sorted(completed, key=_batch_sort_key)

    manifest = build_manifest(draft)
    write_json(draft_path, draft)
    write_json(wdir / "manifest.json", manifest)

    return {
        "work_dir": str(wdir),
        "batch_id": resolved_batch_id,
        "completed_batches": draft["completed_batches"],
        "added": added_counts,
        "updated": updated_counts,
        "timeline_added": timeline_added,
        "totals": {cat: len(draft[cat]) for cat in ENTITY_CATEGORIES}
        | {"timeline": len(draft["timeline"])},
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Idempotently merge a batch delta JSON into draft_entities.json and manifest.json."
    )
    parser.add_argument("--work-dir", required=True, help="Book working directory")
    parser.add_argument("--delta", required=True, help="Path to delta_XX.json")
    parser.add_argument("--batch-id", default=None, help="Override batch_id (e.g. 01)")
    args = parser.parse_args(argv)

    summary = merge_delta(
        work_dir=args.work_dir,
        delta_path=args.delta,
        batch_id=args.batch_id,
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
