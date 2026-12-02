#!/usr/bin/env python3
"""Stage 1: Parse a DRM-free EPUB into CREngine-ordered chapters and [PCT]-marked batches.

Python 3 standard library only.
"""

from __future__ import annotations

import argparse
import html.entities
from html.parser import HTMLParser
import json
import posixpath
import re
import sys
import urllib.parse
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from xray_common import (
    ENTITY_CATEGORIES,
    is_non_narrative_chapter,
    slugify,
    write_json,
)

_NON_FICTION_KEYWORDS = (
    "nonfiction",
    "non-fiction",
    "biography",
    "autobiography",
    "memoir",
    "history",
    "science",
    "philosophy",
    "psychology",
    "economics",
    "business",
    "self-help",
    "reference",
    "textbook",
    "politics",
    "technology",
    "programming",
    "medicine",
    "medical",
    "education",
    "religion",
    "essays",
    "journalism",
    "finance",
    "sociology",
)

_XML_SAFE_ENTITIES = {"lt", "gt", "amp", "apos", "quot"}
_ENTITY_RE = re.compile(r"&([A-Za-z][A-Za-z0-9]+);")

_BLOCK_TAGS = frozenset({
    "address", "article", "aside", "blockquote", "dd", "div", "dl", "dt",
    "fieldset", "figcaption", "figure", "footer", "form", "h1", "h2", "h3",
    "h4", "h5", "h6", "header", "hgroup", "hr", "li", "main", "nav", "ol",
    "p", "pre", "section", "table", "tr", "ul",
})
_PARA_BREAK_TAGS = frozenset({
    "p", "h1", "h2", "h3", "h4", "h5", "h6", "blockquote", "pre", "li", "dt", "dd",
})
_SKIP_TAGS = frozenset({"head", "script", "style", "noscript"})

_FONT_OBFUSCATION_ALGS = frozenset({
    "http://www.idpf.org/2008/embedding",
    "http://ns.adobe.com/pdf/enc#RC",
})


def _replace_html_entities(xml_text: str) -> str:
    """Replace HTML4/5 named entities with numeric character references for ET."""
    def _sub(match: re.Match[str]) -> str:
        name = match.group(1)
        if name in _XML_SAFE_ENTITIES:
            return match.group(0)
        cp = html.entities.name2codepoint.get(name)
        if cp is not None:
            return f"&#{cp};"
        return match.group(0)

    return _ENTITY_RE.sub(_sub, xml_text)


def _parse_xml_bytes(raw: bytes) -> ET.Element:
    text = raw.decode("utf-8", errors="replace")
    # Strip UTF-8 BOM if present
    if text.startswith("\ufeff"):
        text = text[1:]
    try:
        return ET.fromstring(text)
    except ET.ParseError:
        cleaned = _replace_html_entities(text)
        return ET.fromstring(cleaned)


def _local_name(tag: str) -> str:
    if "}" in tag:
        return tag.rsplit("}", 1)[1]
    if ":" in tag:
        return tag.rsplit(":", 1)[1]
    return tag


def _norm_zip_path(path: str) -> str:
    norm = posixpath.normpath(path.replace("\\", "/")).lstrip("/")
    if norm == ".":
        return ""
    return norm


def _resolve_href(base_file: str, rel_href: str) -> tuple[str, str]:
    """Resolve rel_href relative to base_file inside the zip, returning (path, fragment)."""
    if not rel_href:
        return ("", "")
    raw = rel_href.strip()
    if "#" in raw:
        path_part, frag_part = raw.split("#", 1)
    else:
        path_part, frag_part = raw, ""
    path_part = urllib.parse.unquote(path_part)
    frag_part = urllib.parse.unquote(frag_part)
    if not path_part:
        return (_norm_zip_path(base_file), frag_part)
    base_dir = posixpath.dirname(_norm_zip_path(base_file))
    joined = posixpath.join(base_dir, path_part) if base_dir else path_part
    return (_norm_zip_path(joined), frag_part)


def _build_zip_lookup(zf: zipfile.ZipFile) -> dict[str, str]:
    lookup: dict[str, str] = {}
    for name in zf.namelist():
        norm = _norm_zip_path(name)
        lookup[norm] = name
        lookup.setdefault(norm.lower(), name)
    return lookup


def _read_zip_member(zf: zipfile.ZipFile, lookup: dict[str, str], path: str) -> bytes:
    norm = _norm_zip_path(path)
    actual = lookup.get(norm) or lookup.get(norm.lower())
    if not actual:
        raise FileNotFoundError(f"EPUB member not found: {path}")
    return zf.read(actual)


def _check_drm(zf: zipfile.ZipFile, lookup: dict[str, str]) -> None:
    enc_key = "META-INF/encryption.xml"
    if enc_key not in lookup and enc_key.lower() not in lookup:
        return
    try:
        root = _parse_xml_bytes(_read_zip_member(zf, lookup, enc_key))
    except Exception:
        return
    for elem in root.iter():
        if _local_name(elem.tag) == "EncryptionMethod":
            alg = (elem.attrib.get("Algorithm") or "").strip()
            if alg and alg not in _FONT_OBFUSCATION_ALGS:
                raise RuntimeError(
                    f"EPUB appears to be DRM-protected (encryption algorithm: {alg})"
                )


class _XHTMLTextExtractor(HTMLParser):
    """Extract clean plain text and anchor character offsets from XHTML/HTML."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.length: int = 0
        self.anchors: dict[str, int] = {}
        self.skip_depth: int = 0
        self.in_title: bool = False
        self.doc_title_parts: list[str] = []
        self.first_heading_parts: list[str] = []
        self._in_heading: bool = False
        self._captured_heading: bool = False

    def _trailing_newlines(self) -> int:
        count = 0
        for chunk in reversed(self.parts):
            for ch in reversed(chunk):
                if ch == "\n":
                    count += 1
                else:
                    return count
        return count

    def _append_raw(self, s: str) -> None:
        if not s:
            return
        self.parts.append(s)
        self.length += len(s)

    def _ensure_newlines(self, needed: int) -> None:
        if self.length == 0:
            return
        have = self._trailing_newlines()
        if have < needed:
            self._append_raw("\n" * (needed - have))

    def _record_anchors(self, attrs: list[tuple[str, str | None]]) -> None:
        for k, v in attrs:
            if k and k.lower() in ("id", "name") and v:
                aid = v.strip()
                if aid and aid not in self.anchors:
                    self.anchors[aid] = self.length

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        if t in _SKIP_TAGS:
            self.skip_depth += 1
            if t == "head":
                pass
            return
        if t == "title" and self.skip_depth > 0:
            self.in_title = True
            return
        if self.skip_depth > 0:
            return

        if t == "br":
            self._ensure_newlines(1)
        elif t == "hr":
            self._ensure_newlines(2)
        elif t in _BLOCK_TAGS:
            self._ensure_newlines(1)

        if t in ("h1", "h2") and not self._captured_heading:
            self._in_heading = True

        self._record_anchors(attrs)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        if self.skip_depth > 0:
            return
        if t == "br":
            self._ensure_newlines(1)
        elif t == "hr":
            self._ensure_newlines(2)
        elif t in _BLOCK_TAGS:
            self._ensure_newlines(1)
        self._record_anchors(attrs)

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t == "title":
            self.in_title = False
        if t in _SKIP_TAGS:
            if self.skip_depth > 0:
                self.skip_depth -= 1
            return
        if self.skip_depth > 0:
            return

        if t in ("h1", "h2") and self._in_heading:
            self._in_heading = False
            if "".join(self.first_heading_parts).strip():
                self._captured_heading = True

        if t in _PARA_BREAK_TAGS:
            self._ensure_newlines(2)
        elif t in _BLOCK_TAGS:
            self._ensure_newlines(1)

    def handle_data(self, data: str) -> None:
        if self.in_title:
            self.doc_title_parts.append(data)
            return
        if self.skip_depth > 0:
            return

        # Collapse internal newlines/tabs/multiple spaces to single spaces
        collapsed = re.sub(r"[ \t\r\n]+", " ", data)
        if not collapsed:
            return

        # Avoid leading space right after a newline or at start of document
        if self.length == 0 or self._trailing_newlines() > 0:
            collapsed = collapsed.lstrip(" ")
        elif self.parts and self.parts[-1].endswith(" "):
            collapsed = collapsed.lstrip(" ")

        if not collapsed:
            return

        if self._in_heading:
            self.first_heading_parts.append(collapsed)

        self._append_raw(collapsed)

    def get_result(self) -> tuple[str, dict[str, int], str]:
        text = "".join(self.parts)
        fallback_title = (
            "".join(self.first_heading_parts).strip()
            or "".join(self.doc_title_parts).strip()
        )
        return (text, self.anchors, fallback_title)


def _extract_xhtml(raw_bytes: bytes) -> tuple[str, dict[str, int], str]:
    text_in = raw_bytes.decode("utf-8", errors="replace")
    parser = _XHTMLTextExtractor()
    parser.feed(text_in)
    parser.close()
    return parser.get_result()


def _strip_html_tags(text: str) -> str:
    if "<" not in text:
        return re.sub(r"\s+", " ", text).strip()
    extracted, _, _ = _extract_xhtml(text.encode("utf-8"))
    return re.sub(r"\s+", " ", extracted).strip()


def _parse_container_and_opf(
    zf: zipfile.ZipFile, lookup: dict[str, str]
) -> tuple[str, dict[str, Any], dict[str, dict[str, Any]], list[dict[str, Any]], str | None]:
    container_root = _parse_xml_bytes(_read_zip_member(zf, lookup, "META-INF/container.xml"))
    opf_path: str | None = None
    for elem in container_root.iter():
        if _local_name(elem.tag) == "rootfile":
            fp = elem.attrib.get("full-path")
            mt = elem.attrib.get("media-type", "")
            if fp and (mt == "application/oebps-package+xml" or opf_path is None):
                opf_path = _norm_zip_path(fp)
                if mt == "application/oebps-package+xml":
                    break
    if not opf_path:
        raise ValueError("META-INF/container.xml does not specify a rootfile OPF path")

    opf_root = _parse_xml_bytes(_read_zip_member(zf, lookup, opf_path))

    title = ""
    creators: list[str] = []
    language = ""
    description = ""
    subjects: list[str] = []
    series = ""
    collections: dict[str, str] = {}
    collection_types: dict[str, str] = {}

    metadata_el = next(
        (el for el in opf_root if _local_name(el.tag) == "metadata"), None
    )
    if metadata_el is not None:
        for child in metadata_el:
            lname = _local_name(child.tag)
            txt = "".join(child.itertext()).strip()
            if lname == "title" and txt and not title:
                title = re.sub(r"\s+", " ", txt)
            elif lname == "creator" and txt:
                creators.append(re.sub(r"\s+", " ", txt))
            elif lname == "language" and txt and not language:
                language = txt
            elif lname == "description" and txt and not description:
                description = _strip_html_tags(txt)
            elif lname == "subject" and txt:
                subj = re.sub(r"\s+", " ", txt)
                if subj not in subjects:
                    subjects.append(subj)
            elif lname == "meta":
                m_name = (child.attrib.get("name") or "").strip()
                m_content = (child.attrib.get("content") or "").strip()
                m_prop = (child.attrib.get("property") or "").strip()
                m_id = (child.attrib.get("id") or "").strip()
                m_refines = (child.attrib.get("refines") or "").strip().lstrip("#")
                if m_name == "calibre:series" and m_content and not series:
                    series = m_content
                elif m_prop == "belongs-to-collection" and txt:
                    key = m_id or f"_anon_{len(collections)}"
                    collections[key] = re.sub(r"\s+", " ", txt)
                elif m_prop == "collection-type" and m_refines and txt:
                    collection_types[m_refines] = txt.lower()

    if not series and collections:
        for cid, cname in collections.items():
            if collection_types.get(cid) == "series":
                series = cname
                break
        if not series:
            series = next(iter(collections.values()))

    manifest: dict[str, dict[str, Any]] = {}
    manifest_el = next(
        (el for el in opf_root if _local_name(el.tag) == "manifest"), None
    )
    if manifest_el is not None:
        for item in manifest_el:
            if _local_name(item.tag) != "item":
                continue
            item_id = item.attrib.get("id", "")
            href = item.attrib.get("href", "")
            if not item_id or not href:
                continue
            resolved_href, _ = _resolve_href(opf_path, href)
            props = set((item.attrib.get("properties") or "").split())
            manifest[item_id] = {
                "id": item_id,
                "href": resolved_href,
                "media_type": item.attrib.get("media-type", ""),
                "properties": props,
            }

    spine: list[dict[str, Any]] = []
    ncx_id: str | None = None
    spine_el = next((el for el in opf_root if _local_name(el.tag) == "spine"), None)
    if spine_el is not None:
        ncx_id = spine_el.attrib.get("toc")
        for iref in spine_el:
            if _local_name(iref.tag) != "itemref":
                continue
            idref = iref.attrib.get("idref", "")
            if idref in manifest:
                entry = dict(manifest[idref])
                entry["linear"] = iref.attrib.get("linear", "yes").lower() != "no"
                spine.append(entry)

    meta = {
        "title": title,
        "author": ", ".join(creators),
        "language": language,
        "series": series,
        "description": description,
        "subjects": subjects,
    }
    return opf_path, meta, manifest, spine, ncx_id


def _clean_toc_title(raw: str) -> str:
    return re.sub(r"\s+", " ", (raw or "")).strip()


def _parse_epub3_nav(
    nav_bytes: bytes, nav_path: str
) -> list[dict[str, Any]]:
    root = _parse_xml_bytes(nav_bytes)
    nav_nodes = [el for el in root.iter() if _local_name(el.tag) == "nav"]
    toc_nav: ET.Element | None = None

    for nav in nav_nodes:
        for attr_k, attr_v in nav.attrib.items():
            aname = _local_name(attr_k).lower()
            aval = attr_v.strip().lower()
            if (aname == "type" and "toc" in aval.split()) or (
                aname == "role" and aval == "doc-toc"
            ):
                toc_nav = nav
                break
        if toc_nav is not None:
            break

    if toc_nav is None:
        for nav in nav_nodes:
            if any(_local_name(ch.tag) == "ol" for ch in nav):
                toc_nav = nav
                break

    if toc_nav is None:
        return []

    entries: list[dict[str, Any]] = []

    def _walk_ol(ol_el: ET.Element, depth: int) -> None:
        for li in ol_el:
            if _local_name(li.tag) != "li":
                continue
            label = ""
            href_rel = ""
            child_ols: list[ET.Element] = []
            for ch in li:
                cname = _local_name(ch.tag)
                if cname == "a" and not label:
                    label = _clean_toc_title("".join(ch.itertext()))
                    href_rel = ch.attrib.get("href", "")
                elif cname == "span" and not label:
                    label = _clean_toc_title("".join(ch.itertext()))
                elif cname == "ol":
                    child_ols.append(ch)
            if not label:
                # Fallback: text directly inside li before any nested ol
                parts = [li.text or ""]
                for ch in li:
                    if _local_name(ch.tag) == "ol":
                        break
                    parts.append("".join(ch.itertext()))
                    parts.append(ch.tail or "")
                label = _clean_toc_title("".join(parts))

            if href_rel:
                file_path, frag = _resolve_href(nav_path, href_rel)
            else:
                file_path, frag = ("", "")

            entries.append({
                "title": label,
                "depth": depth,
                "href": file_path,
                "fragment": frag,
            })
            for sub_ol in child_ols:
                _walk_ol(sub_ol, depth + 1)

    for child in toc_nav:
        if _local_name(child.tag) == "ol":
            _walk_ol(child, 1)

    return entries


def _parse_ncx_toc(ncx_bytes: bytes, ncx_path: str) -> list[dict[str, Any]]:
    root = _parse_xml_bytes(ncx_bytes)
    nav_map = next((el for el in root.iter() if _local_name(el.tag) == "navMap"), None)
    if nav_map is None:
        return []

    entries: list[dict[str, Any]] = []

    def _walk_points(parent: ET.Element, depth: int) -> None:
        for child in parent:
            if _local_name(child.tag) != "navPoint":
                continue
            label = ""
            src = ""
            for sub in child:
                sname = _local_name(sub.tag)
                if sname == "navLabel":
                    text_el = next(
                        (t for t in sub.iter() if _local_name(t.tag) == "text"), None
                    )
                    if text_el is not None:
                        label = _clean_toc_title("".join(text_el.itertext()))
                elif sname == "content":
                    src = sub.attrib.get("src", "")

            if src:
                file_path, frag = _resolve_href(ncx_path, src)
            else:
                file_path, frag = ("", "")

            entries.append({
                "title": label,
                "depth": depth,
                "href": file_path,
                "fragment": frag,
            })
            _walk_points(child, depth + 1)

    _walk_points(nav_map, 1)
    return entries


def _infer_book_type(requested: str, meta: dict[str, Any]) -> str:
    if requested in ("fiction", "non_fiction"):
        return requested
    haystack = " ".join(meta.get("subjects", []) + [meta.get("description", "")]).lower()
    for kw in _NON_FICTION_KEYWORDS:
        if kw in haystack:
            return "non_fiction"
    return "fiction"


def _inject_pct_markers(text: str) -> str:
    """Inject [PCT 0.00], [PCT 0.10], ..., [PCT 1.00] markers every 10% of chapter char length."""
    if not text:
        return "[PCT 0.00]\n[PCT 1.00]"

    n = len(text)
    insertions: list[tuple[int, str]] = [(0, "[PCT 0.00]\n")]
    min_pos = 0

    for k in range(1, 10):
        target = int(round(n * (k / 10.0)))
        pos = max(min_pos, min(n, target))

        # Snap to nearby whitespace/newline so words are never split mid-token
        if 0 < pos < n and not text[pos].isspace() and not text[pos - 1].isspace():
            best_pos: int | None = None
            for offset in range(1, 80):
                fwd = pos + offset
                if fwd <= n and (fwd == n or text[fwd].isspace()):
                    best_pos = fwd
                    break
                bwd = pos - offset
                if bwd > min_pos and text[bwd - 1].isspace():
                    best_pos = bwd
                    break
            if best_pos is not None:
                pos = best_pos

        min_pos = pos
        insertions.append((pos, f"\n[PCT {k / 10.0:.2f}]\n"))

    insertions.append((n, "\n[PCT 1.00]"))

    out: list[str] = []
    cursor = 0
    for pos, marker in insertions:
        if pos > cursor:
            out.append(text[cursor:pos])
        out.append(marker)
        cursor = pos
    if cursor < n:
        out.append(text[cursor:])
    return "".join(out)


def _pack_batches(
    toc_entries: list[dict[str, Any]],
    chapter_texts: dict[int, str],
    target_words: int,
    max_words: int,
) -> list[dict[str, Any]]:
    narrative = [
        e for e in toc_entries
        if not e["skip_narrative"] and e["word_count"] > 0
    ]
    if not narrative:
        return []

    raw_batches: list[list[dict[str, Any]]] = []
    current: list[dict[str, Any]] = []
    current_words = 0

    for entry in narrative:
        wc = entry["word_count"]
        if current and (current_words + wc > max_words or current_words >= target_words):
            raw_batches.append(current)
            current = []
            current_words = 0
        current.append(entry)
        current_words += wc

    if current:
        raw_batches.append(current)

    width = max(2, len(str(len(raw_batches))))
    batches: list[dict[str, Any]] = []
    for idx, ch_list in enumerate(raw_batches, start=1):
        batch_id = f"{idx:0{width}d}"
        chunks: list[str] = []
        total_words = 0
        for ch in ch_list:
            cidx = ch["chapter_index"]
            title = ch["title"]
            marked = _inject_pct_markers(chapter_texts[cidx])
            chunks.append(f"=== CHAPTER {cidx}: {title} ===\n{marked}")
            total_words += ch["word_count"]
        batches.append({
            "batch_id": batch_id,
            "file": f"batches/batch_{batch_id}.txt",
            "chapter_indices": [c["chapter_index"] for c in ch_list],
            "chapter_titles": [c["title"] for c in ch_list],
            "word_count": total_words,
            "content": "\n\n".join(chunks) + "\n",
        })
    return batches


def parse_epub(
    epub_path: str | Path,
    work_dir: str | Path | None = None,
    book_type: str = "auto",
    target_words: int = 20000,
    max_words: int = 25000,
) -> dict[str, Any]:
    """Parse an EPUB file and emit work_dir artifacts + return summary dict."""
    epub = Path(epub_path).resolve()
    if not epub.is_file():
        raise FileNotFoundError(f"EPUB file not found: {epub}")

    book_stem = epub.stem
    book_slug = slugify(book_stem)
    if work_dir is None:
        out_dir = SCRIPT_DIR.parent / "work" / book_slug
    else:
        out_dir = Path(work_dir).resolve()

    out_dir.mkdir(parents=True, exist_ok=True)
    chapters_dir = out_dir / "chapters"
    batches_dir = out_dir / "batches"
    deltas_dir = out_dir / "deltas"
    chapters_dir.mkdir(parents=True, exist_ok=True)
    batches_dir.mkdir(parents=True, exist_ok=True)
    deltas_dir.mkdir(parents=True, exist_ok=True)

    warnings: list[str] = []

    with zipfile.ZipFile(epub, "r") as zf:
        lookup = _build_zip_lookup(zf)
        _check_drm(zf, lookup)
        _opf_path, meta, manifest, spine, ncx_id = _parse_container_and_opf(zf, lookup)

        if not meta["title"]:
            meta["title"] = book_stem

        # CREngine TOC resolution: EPUB3 properties="nav" first, EPUB2 toc.ncx fallback
        raw_toc: list[dict[str, Any]] = []
        nav_item = next(
            (item for item in manifest.values() if "nav" in item["properties"]),
            None,
        )
        if nav_item is not None:
            try:
                nav_bytes = _read_zip_member(zf, lookup, nav_item["href"])
                raw_toc = _parse_epub3_nav(nav_bytes, nav_item["href"])
            except Exception as exc:
                warnings.append(f"Failed to parse EPUB3 nav TOC ({nav_item['href']}): {exc}")

        if not raw_toc:
            ncx_item = manifest.get(ncx_id) if ncx_id else None
            if ncx_item is None:
                ncx_item = next(
                    (
                        item
                        for item in manifest.values()
                        if item["media_type"] == "application/x-dtbncx+xml"
                    ),
                    None,
                )
            if ncx_item is not None:
                try:
                    ncx_bytes = _read_zip_member(zf, lookup, ncx_item["href"])
                    raw_toc = _parse_ncx_toc(ncx_bytes, ncx_item["href"])
                except Exception as exc:
                    warnings.append(f"Failed to parse EPUB2 NCX TOC ({ncx_item['href']}): {exc}")

        # Build linear stream from spine (+ any extra TOC-referenced XHTML files)
        ordered_files: list[str] = []
        seen_files: set[str] = set()
        for sp in spine:
            hp = sp["href"]
            if hp not in seen_files:
                seen_files.add(hp)
                ordered_files.append(hp)
        for entry in raw_toc:
            hp = entry.get("href", "")
            if hp and hp not in seen_files and (hp in lookup or hp.lower() in lookup):
                seen_files.add(hp)
                ordered_files.append(hp)

        stream_parts: list[str] = []
        stream_len = 0
        file_global_start: dict[str, int] = {}
        file_anchors: dict[str, dict[str, int]] = {}
        file_fallback_titles: dict[str, str] = {}

        for fpath in ordered_files:
            try:
                raw_bytes = _read_zip_member(zf, lookup, fpath)
            except FileNotFoundError:
                warnings.append(f"Spine/TOC file missing from archive: {fpath}")
                continue
            text, anchors, fb_title = _extract_xhtml(raw_bytes)
            if stream_parts and not stream_parts[-1].endswith("\n"):
                stream_parts.append("\n\n")
                stream_len += 2
            file_global_start[fpath] = stream_len
            file_anchors[fpath] = anchors
            file_fallback_titles[fpath] = fb_title
            stream_parts.append(text)
            stream_len += len(text)

        full_stream = "".join(stream_parts)

        has_toc = bool(raw_toc)
        if not has_toc:
            warnings.append(
                "EPUB has no TOC (neither nav.xhtml nor toc.ncx); "
                "fell back to spine document order. Chapter-level spoiler gating "
                "on KOReader cannot resolve TOC chapters."
            )
            for sp in spine:
                if not sp.get("linear", True):
                    continue
                mt = sp.get("media_type", "")
                if mt and "html" not in mt and "xml" not in mt:
                    continue
                hp = sp["href"]
                fb = file_fallback_titles.get(hp, "") or Path(hp).stem
                raw_toc.append({
                    "title": fb,
                    "depth": 1,
                    "href": hp,
                    "fragment": "",
                })

        # Resolve global stream start positions for all TOC entries
        positions: list[int | None] = []
        for idx, entry in enumerate(raw_toc, start=1):
            hp = entry.get("href", "")
            frag = entry.get("fragment", "")
            if not hp or hp not in file_global_start:
                positions.append(None)
                continue
            base_off = file_global_start[hp]
            if frag:
                anchors = file_anchors.get(hp, {})
                if frag in anchors:
                    positions.append(base_off + anchors[frag])
                else:
                    warnings.append(
                        f"TOC entry {idx} ({entry['title']!r}) fragment #{frag} not found in {hp}"
                    )
                    positions.append(base_off)
            else:
                positions.append(base_off)

        unique_sorted_pos = sorted({p for p in positions if p is not None})
        next_pos_map: dict[int, int] = {}
        for i, p in enumerate(unique_sorted_pos):
            next_pos_map[p] = (
                unique_sorted_pos[i + 1] if i + 1 < len(unique_sorted_pos) else len(full_stream)
            )

        # If multiple TOC entries resolve to the exact same stream position (e.g. Part I + Ch 1),
        # give the slice to the last/most specific entry at that offset so text is never duplicated.
        last_owner_for_pos: dict[int, int] = {}
        for i, p in enumerate(positions):
            if p is not None:
                last_owner_for_pos[p] = i

        toc_out: list[dict[str, Any]] = []
        chapter_texts: dict[int, str] = {}

        for i, entry in enumerate(raw_toc):
            cidx = i + 1
            pos = positions[i]
            if pos is not None and last_owner_for_pos.get(pos) == i:
                end_pos = next_pos_map[pos]
                ch_text = full_stream[pos:end_pos].strip()
            else:
                ch_text = ""

            chapter_texts[cidx] = ch_text
            ch_file = chapters_dir / f"ch_{cidx:04d}.txt"
            ch_file.write_text(ch_text, encoding="utf-8")

            skip_narr = is_non_narrative_chapter(entry["title"])
            wc = len(ch_text.split())
            cc = len(ch_text)

            toc_out.append({
                "chapter_index": cidx,
                "title": entry["title"],
                "depth": entry["depth"],
                "href": entry["href"],
                "fragment": entry["fragment"],
                "skip_narrative": skip_narr,
                "word_count": wc,
                "char_count": cc,
            })

    resolved_book_type = _infer_book_type(book_type, meta)
    book_meta = {
        "title": meta["title"],
        "author": meta["author"],
        "language": meta["language"],
        "series": meta["series"],
        "description": meta["description"],
        "subjects": meta["subjects"],
        "book_slug": book_slug,
        "book_stem": book_stem,
        "epub_path": str(epub),
        "book_type": resolved_book_type,
        "has_toc": has_toc,
        "warnings": warnings,
    }

    # Clear stale batch files from any prior run in the same work_dir
    for old_batch in batches_dir.glob("batch_*.txt"):
        old_batch.unlink()

    batches = _pack_batches(toc_out, chapter_texts, target_words, max_words)
    if not batches:
        warnings.append("No narrative chapters with non-zero word count were found for batching.")

    batches_index: list[dict[str, Any]] = []
    for b in batches:
        b_path = out_dir / b["file"]
        b_path.write_text(b["content"], encoding="utf-8")
        batches_index.append({
            "batch_id": b["batch_id"],
            "file": b["file"],
            "chapter_indices": b["chapter_indices"],
            "chapter_titles": b["chapter_titles"],
            "word_count": b["word_count"],
        })

    manifest = {
        "book_meta": book_meta,
        "completed_batches": [],
        "entities": {cat: [] for cat in ENTITY_CATEGORIES},
    }
    draft = {
        "book_meta": book_meta,
        "completed_batches": [],
        "characters": [],
        "locations": [],
        "terms": [],
        "historical_figures": [],
        "timeline": [],
    }

    write_json(out_dir / "book_meta.json", book_meta)
    write_json(out_dir / "toc.json", toc_out)
    write_json(out_dir / "batches_index.json", batches_index)
    write_json(out_dir / "manifest.json", manifest)
    write_json(out_dir / "draft_entities.json", draft)

    summary = {
        "work_dir": str(out_dir),
        "book_meta": book_meta,
        "total_toc_entries": len(toc_out),
        "narrative_chapters": sum(1 for e in toc_out if not e["skip_narrative"] and e["word_count"] > 0),
        "skipped_chapters": sum(1 for e in toc_out if e["skip_narrative"]),
        "total_words": sum(e["word_count"] for e in toc_out),
        "batch_count": len(batches_index),
        "batches": batches_index,
        "warnings": warnings,
    }
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Parse an EPUB into CREngine-ordered chapters and [PCT]-marked batches."
    )
    parser.add_argument("epub_path", help="Path to the input DRM-free .epub file")
    parser.add_argument(
        "--work-dir",
        default=None,
        help="Working directory (default: <epub-xray>/work/<book_slug>)",
    )
    parser.add_argument(
        "--book-type",
        choices=("auto", "fiction", "non_fiction"),
        default="auto",
        help="Book type classification",
    )
    parser.add_argument(
        "--target-words",
        type=int,
        default=20000,
        help="Target words per batch (default: 20000)",
    )
    parser.add_argument(
        "--max-words",
        type=int,
        default=25000,
        help="Maximum words per batch before splitting (default: 25000)",
    )
    args = parser.parse_args(argv)

    summary = parse_epub(
        epub_path=args.epub_path,
        work_dir=args.work_dir,
        book_type=args.book_type,
        target_words=args.target_words,
        max_words=args.max_words,
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
