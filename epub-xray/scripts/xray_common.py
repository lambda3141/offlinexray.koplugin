"""Shared utilities and schema normalizers for the epub-xray Python pipeline.

Python 3 standard library only.
"""

from __future__ import annotations

import copy
import json
import re
from pathlib import Path
from typing import Any

ENTITY_CATEGORIES: tuple[str, ...] = (
    "characters",
    "locations",
    "terms",
    "historical_figures",
)

_ENTITY_TYPE_MAP: dict[str, str] = {
    "character": "characters",
    "characters": "characters",
    "location": "locations",
    "locations": "locations",
    "term": "terms",
    "terms": "terms",
    "historical_figure": "historical_figures",
    "historical_figures": "historical_figures",
    "historical": "historical_figures",
}

_NON_NARRATIVE_PATTERNS: tuple[re.Pattern[str], ...] = tuple(
    re.compile(pat)
    for pat in (
        r"^cover$",
        r"^title",
        r"^half-title",
        r"^copyright",
        r"^table of contents",
        r"^contents$",
        r"^dedication",
        r"^acknowledg(?:e)?ment",
        r"^also by",
        r"^other books",
        r"^about the author",
        r"^about the",
        r"^epigraph$",
        r"^foreword$",
        r"^preface$",
        r"^appendix",
        r"^glossary",
        r"^index$",
        r"^notes$",
        r"^bibliography",
        r"^colophon",
        r"^frontispiece",
        r"^books by",
        r"^praise for",
        r"^reviews",
        r"^blurb",
    )
)

_WORD_TO_NUM: dict[str, int] = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
    "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15,
    "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19, "twenty": 20,
    "twenty-one": 21, "twenty-two": 22, "twenty-three": 23, "twenty-four": 24,
    "twenty-five": 25, "twenty-six": 26, "twenty-seven": 27, "twenty-eight": 28,
    "twenty-nine": 29, "thirty": 30, "thirty-one": 31, "thirty-two": 32,
    "thirty-three": 33, "thirty-four": 34, "thirty-five": 35, "thirty-six": 36,
    "thirty-seven": 37, "thirty-eight": 38, "thirty-nine": 39, "forty": 40,
    "forty-one": 41, "forty-two": 42, "forty-three": 43, "forty-four": 44,
    "forty-five": 45, "forty-six": 46, "forty-seven": 47, "forty-eight": 48,
    "forty-nine": 49, "fifty": 50,
}

_ROMAN_MAP: dict[str, int] = {
    "i": 1, "v": 5, "x": 10, "l": 50, "c": 100, "d": 500, "m": 1000,
}

MAX_JSON_CACHE_BYTES = 5 * 1024 * 1024  # 5242880 bytes
MINIFY_THRESHOLD_BYTES = 1 * 1024 * 1024  # 1048576 bytes


def load_json(path: str | Path) -> Any:
    """Read and decode a UTF-8 JSON file."""
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def write_json(path: str | Path, data: Any, minify: bool = False) -> int:
    """Serialize data as UTF-8 JSON to path and return byte size written."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    if minify:
        text = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    else:
        text = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    raw = text.encode("utf-8")
    target.write_bytes(raw)
    return len(raw)


def normalize_entity_type(entity_type: str) -> str:
    """Normalize singular/plural entity category name to canonical plural key."""
    key = (entity_type or "").strip().lower()
    if key not in _ENTITY_TYPE_MAP:
        raise ValueError(f"Unknown entity_type: {entity_type!r}")
    return _ENTITY_TYPE_MAP[key]


def is_non_narrative_chapter(title: str | None) -> bool:
    """Return True if TOC title matches CREngine/xray_data.lua non-narrative skip patterns."""
    if not title or not isinstance(title, str):
        return True
    lower = re.sub(r"^\s+|\s+$", "", title.lower())
    if not lower:
        return True
    return any(pat.match(lower) for pat in _NON_NARRATIVE_PATTERNS)


def _roman_to_decimal(s: str) -> int | None:
    res = 0
    prev = 0
    for ch in reversed(s):
        curr = _ROMAN_MAP.get(ch)
        if curr is None:
            return None
        if curr < prev:
            res -= curr
        else:
            res += curr
        prev = curr
    return res if res > 0 else None


def normalize_chapter_name(name: str) -> str:
    """Mirror xray_data.lua:normalizeChapterName for TOC fallback matching."""
    s = re.sub(r"\s+", " ", (name or "").lower()).strip()
    for word, num in _WORD_TO_NUM.items():
        s = re.sub(rf"(?<![A-Za-z]){re.escape(word)}(?![A-Za-z])", str(num), s)
    s = re.sub(r"^chapter\s*", "", s)
    s = re.sub(r"^ch\.?\s*", "", s)
    s = re.sub(r"^part\s*", "", s)
    s = re.sub(r"^book\s*", "", s)
    if not re.fullmatch(r"\d+", s) and re.fullmatch(r"[ivxlcdm]+", s):
        dec = _roman_to_decimal(s)
        if dec is not None:
            s = str(dec)
    return s


def slugify(text: str) -> str:
    """Create a filesystem-safe lowercase slug."""
    slug = re.sub(r"[^a-z0-9]+", "_", (text or "").lower()).strip("_")
    return slug or "book"


def clean_position_gate(gate: Any) -> dict[str, Any] | None:
    """Return a clean {chapter_index, chapter_pct} dict with page/page_hint stripped."""
    if not isinstance(gate, dict):
        return None
    cleaned = copy.deepcopy(gate)
    cleaned.pop("page", None)
    cleaned.pop("page_hint", None)
    cleaned.pop("ch_start_page", None)
    cleaned.pop("ch_end_page", None)
    if "chapter_index" in cleaned and cleaned["chapter_index"] is not None:
        try:
            cleaned["chapter_index"] = int(cleaned["chapter_index"])
        except (TypeError, ValueError):
            pass
    if "chapter_pct" in cleaned and cleaned["chapter_pct"] is not None:
        try:
            pct = float(cleaned["chapter_pct"])
            cleaned["chapter_pct"] = round(max(0.0, min(1.0, pct)), 4)
        except (TypeError, ValueError):
            cleaned["chapter_pct"] = 0.0
    elif "chapter_index" in cleaned:
        cleaned["chapter_pct"] = 0.0
    return cleaned


def gate_sort_key(gate: dict[str, Any] | None) -> tuple[int, float]:
    """Return comparable (chapter_index, chapter_pct) tuple for chronological ordering."""
    if not isinstance(gate, dict):
        return (1, 0.0)
    try:
        ch = int(gate.get("chapter_index") or 1)
    except (TypeError, ValueError):
        ch = 1
    try:
        pct = float(gate.get("chapter_pct") or 0.0)
    except (TypeError, ValueError):
        pct = 0.0
    return (ch, pct)


def earlier_gate(
    g1: dict[str, Any] | None, g2: dict[str, Any] | None
) -> dict[str, Any] | None:
    """Return whichever non-None gate comes chronologically earlier."""
    if g1 is None:
        return copy.deepcopy(g2)
    if g2 is None:
        return copy.deepcopy(g1)
    return copy.deepcopy(g1 if gate_sort_key(g1) <= gate_sort_key(g2) else g2)


def clean_state_entry(state: dict[str, Any]) -> dict[str, Any]:
    """Normalize a state evolution entry and strip any page/page_hint fields."""
    st = copy.deepcopy(state)
    st.pop("page", None)
    st.pop("page_hint", None)
    st.pop("ch_start_page", None)
    st.pop("ch_end_page", None)
    if "chapter_index" in st and st["chapter_index"] is not None:
        st["chapter_index"] = int(st["chapter_index"])
    if "chapter_pct" in st and st["chapter_pct"] is not None:
        st["chapter_pct"] = round(max(0.0, min(1.0, float(st["chapter_pct"]))), 4)
    else:
        st["chapter_pct"] = 0.0
    return st


def clean_links(links: list[Any] | None) -> list[Any]:
    """Normalize links list, stripping page/page_hint and deduplicating."""
    if not isinstance(links, list):
        return []
    result: list[Any] = []
    seen_str: set[str] = set()
    seen_obj: dict[str, int] = {}
    for item in links:
        if isinstance(item, str):
            val = item.strip()
            if not val:
                continue
            key = val.lower()
            if key not in seen_str and key not in seen_obj:
                seen_str.add(key)
                result.append(val)
        elif isinstance(item, dict):
            name = str(item.get("name") or "").strip()
            if not name:
                continue
            obj = copy.deepcopy(item)
            obj["name"] = name
            if "visible_from" in obj:
                cleaned_vf = clean_position_gate(obj["visible_from"])
                if cleaned_vf is not None:
                    obj["visible_from"] = cleaned_vf
                else:
                    obj.pop("visible_from", None)
            key = name.lower()
            if key in seen_obj:
                # Merge relation / keep earlier visible_from
                existing = result[seen_obj[key]]
                if obj.get("relation") and not existing.get("relation"):
                    existing["relation"] = obj["relation"]
                if "visible_from" in obj or "visible_from" in existing:
                    existing["visible_from"] = earlier_gate(
                        existing.get("visible_from"), obj.get("visible_from")
                    )
            else:
                if key in seen_str:
                    # Upgrade plain string link to structured link
                    result = [
                        r for r in result
                        if not (isinstance(r, str) and r.lower() == key)
                    ]
                    seen_str.discard(key)
                    seen_obj = {
                        r["name"].lower(): idx
                        for idx, r in enumerate(result)
                        if isinstance(r, dict)
                    }
                seen_obj[key] = len(result)
                result.append(obj)
    return result


def normalize_aliases_and_gates(entity: dict[str, Any]) -> None:
    """Lowercase alias_visible_from keys, strip page hints, and sync aliases[]."""
    raw_aliases = entity.get("aliases")
    aliases: list[str] = []
    seen_lower: set[str] = set()
    canonical_lower = str(entity.get("name") or "").strip().lower()

    if isinstance(raw_aliases, list):
        for a in raw_aliases:
            if isinstance(a, str):
                s = a.strip()
                if s and s.lower() not in seen_lower:
                    seen_lower.add(s.lower())
                    aliases.append(s)

    raw_avf = entity.get("alias_visible_from")
    clean_avf: dict[str, dict[str, Any]] = {}
    if isinstance(raw_avf, dict):
        for k, gate in raw_avf.items():
            if not isinstance(k, str) or not k.strip():
                continue
            orig_key = k.strip()
            lower_key = orig_key.lower()
            cleaned_gate = clean_position_gate(gate)
            if cleaned_gate is None:
                continue
            # Never gate the canonical name later than visible_from
            if lower_key == canonical_lower:
                vf_key = gate_sort_key(entity.get("visible_from"))
                if gate_sort_key(cleaned_gate) > vf_key:
                    continue
            if lower_key in clean_avf:
                clean_avf[lower_key] = earlier_gate(clean_avf[lower_key], cleaned_gate)
            else:
                clean_avf[lower_key] = cleaned_gate
            if lower_key not in seen_lower:
                seen_lower.add(lower_key)
                aliases.append(orig_key)

    entity["aliases"] = aliases
    if clean_avf:
        entity["alias_visible_from"] = clean_avf
    elif "alias_visible_from" in entity:
        entity["alias_visible_from"] = {}


def ensure_term_fields(term: dict[str, Any]) -> None:
    """Ensure term has expanded + definition + mirrored description."""
    name = str(term.get("name") or "").strip()
    expanded = term.get("expanded")
    if not isinstance(expanded, str) or not expanded.strip():
        term["expanded"] = name
    else:
        term["expanded"] = expanded.strip()

    defn = term.get("definition")
    desc = term.get("description")
    defn_str = defn.strip() if isinstance(defn, str) else ""
    desc_str = desc.strip() if isinstance(desc, str) else ""

    if defn_str:
        term["definition"] = defn_str
        term["description"] = defn_str
    elif desc_str:
        term["definition"] = desc_str
        term["description"] = desc_str
    else:
        term["definition"] = ""
        term["description"] = ""


def normalize_entity_common(entity: dict[str, Any], category: str) -> dict[str, Any]:
    """Normalize an entity dict in-place (copy) for a given category."""
    ent = copy.deepcopy(entity)
    ent["name"] = str(ent.get("name") or "").strip()
    ent.pop("sort_order", None)

    if "visible_from" in ent:
        vf = clean_position_gate(ent["visible_from"])
        if vf is not None:
            ent["visible_from"] = vf
        else:
            ent.pop("visible_from", None)

    if isinstance(ent.get("states"), list):
        ent["states"] = sorted(
            [clean_state_entry(s) for s in ent["states"] if isinstance(s, dict)],
            key=gate_sort_key,
        )
    elif category != "historical_figures":
        ent.setdefault("states", [])

    ent["links"] = clean_links(ent.get("links"))
    normalize_aliases_and_gates(ent)

    if category == "terms":
        ensure_term_fields(ent)
    elif category == "historical_figures":
        bio = ent.get("biography")
        desc = ent.get("description")
        if (not isinstance(bio, str) or not bio.strip()) and isinstance(desc, str) and desc.strip():
            ent["biography"] = desc.strip()
        elif isinstance(bio, str):
            ent["biography"] = bio.strip()

    ent["source"] = "external"
    return ent


def _summarize_text(text: str, max_len: int = 160) -> str:
    s = re.sub(r"\s+", " ", (text or "")).strip()
    if len(s) <= max_len:
        return s
    cut = s[: max_len - 3]
    if " " in cut:
        cut = cut.rsplit(" ", 1)[0]
    return cut + "..."


def build_manifest(draft: dict[str, Any]) -> dict[str, Any]:
    """Build a compact rolling manifest.json from draft_entities.json."""
    entities_out: dict[str, list[dict[str, Any]]] = {}
    for cat in ENTITY_CATEGORIES:
        compact_list: list[dict[str, Any]] = []
        for ent in draft.get(cat, []):
            raw_desc = ""
            states = ent.get("states") or []
            if states and isinstance(states[-1], dict):
                raw_desc = str(states[-1].get("description") or "")
            if not raw_desc:
                raw_desc = str(
                    ent.get("biography")
                    or ent.get("definition")
                    or ent.get("description")
                    or ""
                )
            entry: dict[str, Any] = {
                "name": ent.get("name", ""),
                "aliases": ent.get("aliases", []),
                "visible_from": ent.get("visible_from"),
                "summary": _summarize_text(raw_desc),
            }
            if cat == "characters":
                last_role = (states[-1].get("role") if states else None) or ent.get("role", "")
                last_status = (states[-1].get("status") if states else None) or ent.get("status", "")
                entry["role"] = last_role or ""
                entry["status"] = last_status or ""
            elif cat == "locations":
                entry["category"] = ent.get("category", "")
            elif cat == "terms":
                entry["expanded"] = ent.get("expanded", ent.get("name", ""))
                entry["category"] = ent.get("category", "")
            elif cat == "historical_figures":
                entry["role"] = ent.get("role", "")
            compact_list.append(entry)
        entities_out[cat] = compact_list

    return {
        "book_meta": draft.get("book_meta", {}),
        "completed_batches": list(draft.get("completed_batches", [])),
        "entities": entities_out,
    }


def resolve_toc_title(
    chapter_raw: str,
    chapter_index_raw: Any,
    toc_entries: list[dict[str, Any]],
) -> tuple[str, int]:
    """Map a timeline chapter title (and optional chapter_index) to verbatim TOC (title, chapter_index).

    Raises ValueError if toc_entries is non-empty and no match can be resolved.
    """
    if not toc_entries:
        idx = int(chapter_index_raw) if chapter_index_raw is not None else 1
        return (chapter_raw.strip(), idx)

    by_index: dict[int, dict[str, Any]] = {
        int(e["chapter_index"]): e for e in toc_entries if "chapter_index" in e
    }
    ch_str = str(chapter_raw or "")
    ch_stripped = ch_str.strip()

    # 1. Exact verbatim match (preferring matching chapter_index if given)
    if chapter_index_raw is not None:
        try:
            idx = int(chapter_index_raw)
            if idx in by_index and by_index[idx]["title"] == ch_str:
                return (by_index[idx]["title"], idx)
            if idx in by_index and by_index[idx]["title"].strip() == ch_stripped:
                return (by_index[idx]["title"], idx)
        except (TypeError, ValueError):
            pass

    for e in toc_entries:
        if e["title"] == ch_str:
            return (e["title"], int(e["chapter_index"]))

    # 2. Case-insensitive / whitespace-normalized exact match
    ch_ws = re.sub(r"\s+", " ", ch_stripped).lower()
    if chapter_index_raw is not None:
        try:
            idx = int(chapter_index_raw)
            if idx in by_index:
                t_ws = re.sub(r"\s+", " ", by_index[idx]["title"].strip()).lower()
                if t_ws == ch_ws:
                    return (by_index[idx]["title"], idx)
        except (TypeError, ValueError):
            pass

    for e in toc_entries:
        if re.sub(r"\s+", " ", e["title"].strip()).lower() == ch_ws:
            return (e["title"], int(e["chapter_index"]))

    # 3. Normalized chapter name (mirrors xray_data.lua:normalizeChapterName)
    norm_target = normalize_chapter_name(ch_stripped)
    if chapter_index_raw is not None:
        try:
            idx = int(chapter_index_raw)
            if idx in by_index:
                if normalize_chapter_name(by_index[idx]["title"]) == norm_target or not ch_stripped:
                    return (by_index[idx]["title"], idx)
        except (TypeError, ValueError):
            pass

    if norm_target:
        for e in toc_entries:
            if normalize_chapter_name(e["title"]) == norm_target:
                return (e["title"], int(e["chapter_index"]))

    raise ValueError(
        f"Timeline chapter {chapter_raw!r} (chapter_index={chapter_index_raw!r}) "
        f"does not match any entry in toc.json"
    )
