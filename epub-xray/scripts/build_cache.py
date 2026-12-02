#!/usr/bin/env python3
"""Stage 4: Apply consolidation_patch.json, compute mention-weighted sort_order,
and emit validated <BookStem>.sdr/xray_cache.json.

Python 3 standard library only.
"""

from __future__ import annotations

import argparse
import copy
import json
import sys
import time
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from xray_common import (
    ENTITY_CATEGORIES,
    MINIFY_THRESHOLD_BYTES,
    clean_links,
    clean_position_gate,
    clean_state_entry,
    earlier_gate,
    ensure_term_fields,
    gate_sort_key,
    load_json,
    normalize_aliases_and_gates,
    normalize_entity_common,
    normalize_entity_type,
    resolve_toc_title,
)


def _get_role_score(role: str | None) -> int:
    """Mirror xray_data.lua:41-95 role weights."""
    if not role or not isinstance(role, str):
        return 0
    r = role.lower()

    if any(k in r for k in ("protagonist", "main character", "lead character", "hero")):
        return 100
    if any(k in r for k in ("private investigator", "lead investigator", "chief investigator")):
        return 100
    if any(k in r for k in ("deuteragonist", "co-lead", "second lead")):
        return 95
    if "detective" in r:
        return 90
    if "investigat" in r:
        if any(k in r for k in ("military", "insurance", "forensic")):
            return 45
        return 90

    if "partner" in r:
        is_personal = any(
            k in r
            for k in (
                "romantic", "ex-", "ex ", "domestic", "life", "dating",
                "spouse", "husband", "wife", "girlfriend", "boyfriend", "'s partner",
            )
        )
        return 25 if is_personal else 85

    if any(k in r for k in ("primary antagonist", "main antagonist", "arch-villain")):
        return 80
    if any(k in r for k in ("antagonist", "villain", "killer", "murderer", "culprit")):
        return 70
    if "victim" in r or "client" in r:
        return 40
    if "suspect" in r or "person of interest" in r:
        return 35
    if any(
        k in r
        for k in (
            "secondary", "supporting", "informant", "fiance", "friend",
            "mother", "father", "brother", "sister",
        )
    ):
        return 30
    if any(k in r for k in ("minor", "background", "incidental", "extra")):
        return 5
    return 20


def _get_entity_role(entity: dict[str, Any]) -> str | None:
    if entity.get("role"):
        return str(entity["role"])
    states = entity.get("states") or []
    for st in reversed(states):
        if isinstance(st, dict) and st.get("role"):
            return str(st["role"])
    return entity.get("category") or entity.get("occupation")


def _get_chapter_count(entity: dict[str, Any]) -> int:
    chapters: set[Any] = set()
    for st in entity.get("states") or []:
        if isinstance(st, dict):
            ch = st.get("chapter_index") or st.get("chapter_title")
            if ch is not None:
                chapters.add(ch)
    return len(chapters)


def compute_sort_orders(
    items: list[dict[str, Any]], lower_text: str
) -> list[dict[str, Any]]:
    """Compute integer sort_order (1..N) mirroring xray_data.lua:38-235."""
    if not items:
        return items

    scored: list[tuple[int, tuple[int, float], int, dict[str, Any]]] = []
    for idx, item in enumerate(items):
        name = str(item.get("name") or "").strip()
        if not name:
            scored.append((0, (999999, 1.0), idx, item))
            continue

        role_score = _get_role_score(_get_entity_role(item))
        freq = 0
        if lower_text:
            lower_name = name.lower()
            count = lower_text.count(lower_name)

            parts = name.split()
            first_name = parts[0] if parts else ""
            last_name = parts[-1] if parts else ""

            if len(first_name) > 3 and first_name != name:
                first_count = lower_text.count(first_name.lower())
                count = max(count, first_count // 2)

            if len(last_name) > 3 and last_name != name and last_name != first_name:
                last_count = lower_text.count(last_name.lower())
                count = max(count, int(last_count / 1.5))

            for alias in item.get("aliases") or []:
                if isinstance(alias, str) and len(alias) > 3:
                    count += lower_text.count(alias.lower())

            name_len_factor = max(1, len(name) // 4)
            freq = max(1, count // name_len_factor) if count > 0 else 0

        ch_count = _get_chapter_count(item)
        if freq > 0:
            score = freq * 100 + role_score * 10 + ch_count * 20
        else:
            score = role_score * 10 + ch_count * 20

        vf_key = gate_sort_key(item.get("visible_from"))
        scored.append((score, vf_key, idx, item))

    # Sort descending by score; tie-break by earliest appearance then original order
    scored.sort(key=lambda tup: (-tup[0], tup[1], tup[2]))

    ordered: list[dict[str, Any]] = []
    for rank, (_, _, _, item) in enumerate(scored, start=1):
        item["sort_order"] = rank
        ordered.append(item)
    return ordered


def _find_entity_index(
    ent_list: list[dict[str, Any]],
    target_name: str,
    rename_map: dict[str, str],
) -> int | None:
    t_lower = target_name.strip().lower()
    mapped = rename_map.get(t_lower, target_name).strip().lower()

    for idx, ent in enumerate(ent_list):
        if ent.get("name", "").lower() in (t_lower, mapped):
            return idx
    for idx, ent in enumerate(ent_list):
        aliases = {a.lower() for a in ent.get("aliases", []) if isinstance(a, str)}
        if t_lower in aliases or mapped in aliases:
            return idx
    return None


def _parse_reveal_aliases(raw: Any) -> dict[str, tuple[str, dict[str, Any] | None]]:
    """Parse reveal_aliases in dict or list form into {lower: (orig_name, clean_gate)}."""
    out: dict[str, tuple[str, dict[str, Any] | None]] = {}
    if isinstance(raw, dict):
        for k, v in raw.items():
            if isinstance(k, str) and k.strip():
                orig = k.strip()
                out[orig.lower()] = (orig, clean_position_gate(v))
    elif isinstance(raw, list):
        for item in raw:
            if isinstance(item, str) and item.strip():
                orig = item.strip()
                out[orig.lower()] = (orig, None)
            elif isinstance(item, dict):
                name = str(item.get("alias") or item.get("name") or "").strip()
                if name:
                    gate = clean_position_gate(item.get("visible_from") or item)
                    out[name.lower()] = (name, gate)
    return out


def _apply_merge(
    ent_list: list[dict[str, Any]],
    merge_spec: dict[str, Any],
    cat: str,
    rename_map: dict[str, str],
) -> list[dict[str, Any]]:
    keep_name = str(merge_spec.get("keep_name") or "").strip()
    merge_names = [
        str(n).strip() for n in (merge_spec.get("merge_names") or []) if str(n).strip()
    ]
    if not keep_name:
        return ent_list

    indices: list[int] = []
    keep_idx = _find_entity_index(ent_list, keep_name, rename_map)
    if keep_idx is not None:
        indices.append(keep_idx)
    for mname in merge_names:
        midx = _find_entity_index(ent_list, mname, rename_map)
        if midx is not None and midx not in indices:
            indices.append(midx)

    if not indices:
        return ent_list

    group = [ent_list[i] for i in indices]

    # Strict spoiler-gated naming:
    # Choose the entity with the earliest visible_from as canonical name owner.
    # Tie-breaker favors keep_idx if visible_from is equal.
    def _canon_rank(pos_in_group: int) -> tuple[int, float, int]:
        ent = group[pos_in_group]
        vf = ent.get("visible_from")
        if vf is None:
            # Treat explicit visible_from at ch 1 as equal to None; if another has later gate, None is <=
            return (1, 0.0, pos_in_group)
        ch, pct = gate_sort_key(vf)
        return (ch, pct, pos_in_group)

    best_pos = min(range(len(group)), key=_canon_rank)
    primary = copy.deepcopy(group[best_pos])
    canonical_name = primary["name"]

    reveal_map = _parse_reveal_aliases(merge_spec.get("reveal_aliases"))
    # If caller specified keep_name != canonical_name, canonical_name stays primary
    # and keep_name becomes a gated alias.
    all_aliases = list(primary.get("aliases", []))
    avf: dict[str, dict[str, Any]] = copy.deepcopy(primary.get("alias_visible_from") or {})
    merged_states = list(primary.get("states") or [])
    merged_links = list(primary.get("links") or [])
    primary_vf = primary.get("visible_from")

    for pos, other in enumerate(group):
        if pos == best_pos:
            continue
        other_name = other["name"]
        rename_map[other_name.lower()] = canonical_name
        if other_name.lower() != canonical_name.lower():
            all_aliases.append(other_name)
            other_vf = other.get("visible_from")
            if other_name.lower() in reveal_map and reveal_map[other_name.lower()][1] is not None:
                gate = reveal_map[other_name.lower()][1]
            elif other_vf is not None and gate_sort_key(other_vf) > gate_sort_key(primary_vf):
                gate = other_vf
            else:
                gate = None
            if gate is not None:
                lk = other_name.lower()
                avf[lk] = earlier_gate(avf.get(lk), gate)  # type: ignore[assignment]

        for a in other.get("aliases", []):
            if isinstance(a, str) and a.lower() != canonical_name.lower():
                all_aliases.append(a)
        for ak, ag in (other.get("alias_visible_from") or {}).items():
            if ak.lower() != canonical_name.lower():
                avf[ak.lower()] = earlier_gate(avf.get(ak.lower()), ag)  # type: ignore[assignment]

        merged_states.extend(other.get("states") or [])
        merged_links.extend(other.get("links") or [])
        primary_vf = earlier_gate(primary_vf, other.get("visible_from"))

        for field in ("description", "role", "status", "occupation", "gender", "category", "biography", "definition"):
            if not primary.get(field) and other.get(field):
                primary[field] = other[field]

    # Apply explicit reveal_aliases entries
    for lk, (orig_alias, gate) in reveal_map.items():
        if lk == canonical_name.lower():
            continue
        all_aliases.append(orig_alias)
        if gate is not None:
            avf[lk] = earlier_gate(avf.get(lk), gate)  # type: ignore[assignment]

    # Deduplicate states
    dedup_states: list[dict[str, Any]] = []
    seen_st: set[tuple[Any, ...]] = set()
    for st in merged_states:
        if not isinstance(st, dict):
            continue
        cst = clean_state_entry(st)
        key = (
            int(cst.get("chapter_index") or 0),
            round(float(cst.get("chapter_pct") or 0.0), 4),
            str(cst.get("role") or "").strip(),
            str(cst.get("status") or "").strip(),
            str(cst.get("change") or "").strip(),
            str(cst.get("description") or "").strip(),
        )
        if key not in seen_st:
            seen_st.add(key)
            dedup_states.append(cst)
    dedup_states.sort(key=gate_sort_key)

    primary["name"] = canonical_name
    if primary_vf is not None:
        primary["visible_from"] = primary_vf
    primary["aliases"] = [
        a for a in all_aliases
        if isinstance(a, str) and a.strip().lower() != canonical_name.lower()
    ]
    primary["alias_visible_from"] = avf
    primary["states"] = dedup_states
    primary["links"] = clean_links(merged_links)
    primary = normalize_entity_common(primary, cat)

    # Record rename for keep_name too if it changed
    rename_map[keep_name.lower()] = canonical_name

    drop_set = set(indices)
    first_idx = min(indices)
    new_list: list[dict[str, Any]] = []
    for idx, ent in enumerate(ent_list):
        if idx == first_idx:
            new_list.append(primary)
        elif idx not in drop_set:
            new_list.append(ent)
    return new_list


def _apply_update(
    ent_list: list[dict[str, Any]],
    upd: dict[str, Any],
    cat: str,
    rename_map: dict[str, str],
) -> None:
    target_name = str(upd.get("name") or "").strip()
    if not target_name:
        return
    idx = _find_entity_index(ent_list, target_name, rename_map)
    if idx is None:
        return

    ent = copy.deepcopy(ent_list[idx])

    for scalar in ("role", "status", "occupation", "gender", "category", "biography", "expanded"):
        if scalar in upd and upd[scalar] is not None:
            ent[scalar] = upd[scalar]

    if "description" in upd and upd["description"] is not None:
        ent["description"] = upd["description"]
    if "definition" in upd and upd["definition"] is not None:
        ent["definition"] = upd["definition"]

    if "visible_from" in upd and upd["visible_from"] is not None:
        vf = clean_position_gate(upd["visible_from"])
        if vf is not None:
            ent["visible_from"] = vf

    if "links" in upd and isinstance(upd["links"], list):
        ent["links"] = clean_links(upd["links"])

    states_override = upd.get("states_overrides")
    if states_override is None:
        states_override = upd.get("states")
    if isinstance(states_override, list):
        ent["states"] = sorted(
            [clean_state_entry(s) for s in states_override if isinstance(s, dict)],
            key=gate_sort_key,
        )

    if "aliases" in upd and isinstance(upd["aliases"], list):
        canon_l = ent["name"].lower()
        ent["aliases"] = [
            str(a).strip() for a in upd["aliases"]
            if isinstance(a, str) and a.strip() and a.strip().lower() != canon_l
        ]

    if "alias_visible_from" in upd and isinstance(upd["alias_visible_from"], dict):
        merged_avf = dict(ent.get("alias_visible_from") or {})
        for k, g in upd["alias_visible_from"].items():
            if isinstance(k, str) and k.strip():
                cg = clean_position_gate(g)
                if cg is not None:
                    merged_avf[k.strip().lower()] = cg
                    if k.strip().lower() not in {a.lower() for a in ent.get("aliases", [])} and k.strip().lower() != ent["name"].lower():
                        ent.setdefault("aliases", []).append(k.strip())
        ent["alias_visible_from"] = merged_avf

    ent_list[idx] = normalize_entity_common(ent, cat)


def _apply_patch(
    data: dict[str, Any], patch: dict[str, Any]
) -> dict[str, Any]:
    rename_map: dict[str, str] = {}

    for merge_spec in patch.get("merges") or []:
        if not isinstance(merge_spec, dict):
            continue
        cat = normalize_entity_type(merge_spec.get("entity_type", ""))
        data[cat] = _apply_merge(data[cat], merge_spec, cat, rename_map)

    for upd in patch.get("updates") or []:
        if not isinstance(upd, dict):
            continue
        cat = normalize_entity_type(upd.get("entity_type", ""))
        _apply_update(data[cat], upd, cat, rename_map)

    for rem in patch.get("removals") or []:
        if not isinstance(rem, dict):
            continue
        cat = normalize_entity_type(rem.get("entity_type", ""))
        rname = str(rem.get("name") or "").strip()
        if not rname:
            continue
        idx = _find_entity_index(data[cat], rname, rename_map)
        if idx is not None:
            data[cat].pop(idx)

    return data


def _read_full_book_text(work_dir: Path) -> str:
    chapters_dir = work_dir / "chapters"
    if not chapters_dir.is_dir():
        return ""
    parts: list[str] = []
    for p in sorted(chapters_dir.glob("ch_*.txt")):
        parts.append(p.read_text(encoding="utf-8", errors="replace"))
    return "\n".join(parts).lower()


def build_cache(
    work_dir: str | Path,
    patch_path: str | Path | None = None,
    output_path: str | Path | None = None,
    model_name: str | None = None,
) -> dict[str, Any]:
    """Assemble and write the final KOReader xray_cache.json."""
    wdir = Path(work_dir).resolve()
    draft = load_json(wdir / "draft_entities.json")
    meta_path = wdir / "book_meta.json"
    book_meta = load_json(meta_path) if meta_path.is_file() else draft.get("book_meta", {})
    toc_path = wdir / "toc.json"
    toc_entries = load_json(toc_path) if toc_path.is_file() else []

    data: dict[str, Any] = {
        cat: [normalize_entity_common(e, cat) for e in (draft.get(cat) or []) if isinstance(e, dict)]
        for cat in ENTITY_CATEGORIES
    }
    raw_timeline = copy.deepcopy(draft.get("timeline") or [])

    patch: dict[str, Any] = {}
    if patch_path is not None:
        ppath = Path(patch_path).resolve()
        if not ppath.is_file():
            raise FileNotFoundError(f"Consolidation patch not found: {ppath}")
        patch = load_json(ppath)
        if not isinstance(patch, dict):
            raise ValueError("Consolidation patch root must be a JSON object")
        data = _apply_patch(data, patch)

    # Re-normalize all entities after patch
    for cat in ENTITY_CATEGORIES:
        normalized_list: list[dict[str, Any]] = []
        for ent in data[cat]:
            nent = normalize_entity_common(ent, cat)
            if cat == "terms":
                ensure_term_fields(nent)
            elif cat == "historical_figures" and not nent.get("biography"):
                nent["biography"] = str(nent.get("description") or "").strip()
            normalized_list.append(nent)
        data[cat] = normalized_list

    # Compute sort_order for characters and historical_figures
    lower_text = _read_full_book_text(wdir)
    data["characters"] = compute_sort_orders(data["characters"], lower_text)
    data["historical_figures"] = compute_sort_orders(data["historical_figures"], lower_text)

    # Normalize timeline entries against toc.json verbatim
    clean_timeline: list[dict[str, Any]] = []
    for ev in raw_timeline:
        if not isinstance(ev, dict):
            continue
        event_text = str(ev.get("event") or "").strip()
        if not event_text:
            continue
        verbatim_title, ch_idx = resolve_toc_title(
            str(ev.get("chapter") or ""),
            ev.get("chapter_index"),
            toc_entries,
        )
        item = copy.deepcopy(ev)
        item.pop("page", None)
        item.pop("page_hint", None)
        item["chapter"] = verbatim_title
        item["chapter_index"] = ch_idx
        item["event"] = event_text
        item["source"] = "external"
        clean_timeline.append(item)
    clean_timeline.sort(key=lambda e: int(e.get("chapter_index") or 0))

    raw_author_info = patch.get("author_info") or {}
    author_name = str(raw_author_info.get("name") or book_meta.get("author") or "").strip()
    author_info: dict[str, Any] = {
        "name": author_name,
        "description": str(raw_author_info.get("description") or "").strip(),
        "birthDate": str(raw_author_info.get("birthDate") or "").strip(),
        "deathDate": str(raw_author_info.get("deathDate") or "").strip(),
    }

    cache: dict[str, Any] = {
        "schema_version": "1.0",
        "book_title": book_meta.get("title") or book_meta.get("book_stem") or "",
        "author": book_meta.get("author") or "",
        "book_type": book_meta.get("book_type") or "fiction",
        "prevent_overwrite": True,
        "read_only": False,
        "external_source": {
            "name": "Antigravity-XRay",
            "prevent_overwrite": True,
            "read_only": False,
            "synced_at": int(time.time()),
            "model": model_name or "Antigravity / Claude",
            "generator_version": "1.0",
        },
        "author_info": author_info,
        "characters": data["characters"],
        "locations": data["locations"],
        "terms": data["terms"],
        "historical_figures": data["historical_figures"],
        "timeline": clean_timeline,
    }

    if output_path is None:
        book_stem = book_meta.get("book_stem") or book_meta.get("book_slug") or "book"
        out_file = SCRIPT_DIR.parent / "output" / f"{book_stem}.sdr" / "xray_cache.json"
    else:
        out_file = Path(output_path).resolve()

    out_file.parent.mkdir(parents=True, exist_ok=True)
    pretty_bytes = (json.dumps(cache, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    minified = len(pretty_bytes) > MINIFY_THRESHOLD_BYTES
    if minified:
        final_bytes = json.dumps(cache, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    else:
        final_bytes = pretty_bytes

    out_file.write_bytes(final_bytes)

    return {
        "output": str(out_file),
        "size_bytes": len(final_bytes),
        "minified": minified,
        "counts": {
            "characters": len(cache["characters"]),
            "locations": len(cache["locations"]),
            "terms": len(cache["terms"]),
            "historical_figures": len(cache["historical_figures"]),
            "timeline": len(cache["timeline"]),
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Assemble final KOReader xray_cache.json from draft_entities.json and optional consolidation_patch.json."
    )
    parser.add_argument("--work-dir", required=True, help="Book working directory")
    parser.add_argument("--patch", default=None, help="Optional consolidation_patch.json")
    parser.add_argument(
        "--output",
        default=None,
        help="Output xray_cache.json path (default: <epub-xray>/output/<book_stem>.sdr/xray_cache.json)",
    )
    parser.add_argument("--model", default=None, help="Model name recorded in external_source")
    args = parser.parse_args(argv)

    summary = build_cache(
        work_dir=args.work_dir,
        patch_path=args.patch,
        output_path=args.output,
        model_name=args.model,
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
