"""Comprehensive unit tests for the epub-xray Python pipeline."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = ROOT_DIR / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from build_cache import build_cache
from merge_delta import merge_delta
from parse_epub import parse_epub
from validate_cache import validate_cache_file


def _build_epub(path: Path, files: dict[str, str]) -> Path:
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("mimetype", "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        for rel, content in files.items():
            zf.writestr(rel, content.encode("utf-8"))
    return path


def _make_epub3_fiction(path: Path) -> Path:
    container = """<?xml version="1.0" encoding="UTF-8"?>
<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
  <rootfiles>
    <rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/>
  </rootfiles>
</container>"""

    opf = """<?xml version="1.0" encoding="UTF-8"?>
<package version="3.0" xmlns="http://www.idpf.org/2007/opf" unique-identifier="uid">
  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
    <dc:identifier id="uid">urn:uuid:12345</dc:identifier>
    <dc:title>Shadows of Glass</dc:title>
    <dc:creator>Elena Vance</dc:creator>
    <dc:language>en</dc:language>
    <dc:subject>Fantasy</dc:subject>
    <dc:description>&lt;p&gt;A tale of intrigue and &amp;ldquo;hidden&amp;rdquo; identities.&lt;/p&gt;</dc:description>
    <meta property="belongs-to-collection" id="col1">Glass Chronicles</meta>
    <meta refines="#col1" property="collection-type">series</meta>
  </metadata>
  <manifest>
    <item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>
    <item id="front" href="Text/front.xhtml" media-type="application/xhtml+xml"/>
    <item id="book" href="Text/book.xhtml" media-type="application/xhtml+xml"/>
    <item id="ch3" href="Text/ch3.xhtml" media-type="application/xhtml+xml"/>
  </manifest>
  <spine>
    <itemref idref="front"/>
    <itemref idref="book"/>
    <itemref idref="ch3"/>
  </spine>
</package>"""

    nav = """<?xml version="1.0" encoding="UTF-8"?>
<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops">
<body>
  <nav epub:type="toc" id="toc">
    <ol>
      <li><a href="Text/front.xhtml#cover">Cover</a></li>
      <li><a href="Text/front.xhtml#copyright">Copyright</a></li>
      <li><a href="Text/front.xhtml#dedication">Dedication</a></li>
      <li>
        <a href="Text/book.xhtml#part1">Part I: The Arrival</a>
        <ol>
          <li><a href="Text/book.xhtml#ch1">Chapter 1: The Harbor</a></li>
          <li><a href="Text/book.xhtml#ch2">Chapter 2: The Signal</a></li>
        </ol>
      </li>
      <li><a href="Text/ch3.xhtml">Chapter 3: The Unmasking</a></li>
      <li><a href="Text/ch3.xhtml#ack">Acknowledgments</a></li>
    </ol>
  </nav>
</body>
</html>"""

    front = """<?xml version="1.0" encoding="UTF-8"?>
<html xmlns="http://www.w3.org/1999/xhtml">
<body>
  <div id="cover"><p>Shadows of Glass Cover Page</p></div>
  <div id="copyright"><p>Copyright 2026 Elena Vance.</p></div>
  <div id="dedication"><p>For readers everywhere.</p></div>
</body>
</html>"""

    ch1_body = " ".join(
        ["The Hooded Man watched the harbor at dawn with Kira and Captain Dorn."] * 25
    )
    ch2_body = " ".join(
        ["Kira met The Hooded Man inside the Obsidian Tower to discuss the Glass Pact."] * 25
    )
    book = f"""<?xml version="1.0" encoding="UTF-8"?>
<html xmlns="http://www.w3.org/1999/xhtml">
<body>
  <section id="part1">
    <h1 id="ch1">Chapter 1: The Harbor</h1>
    <p>{ch1_body}</p>
    <h1 id="ch2">Chapter 2: The Signal</h1>
    <p>{ch2_body}</p>
  </section>
</body>
</html>"""

    ch3_body = " ".join(
        ["At midnight Kira confronted Marcus Vance, who lowered his hood. Marcus Vance was The Hooded Man all along, while Kira and Kira alone held the key."] * 25
    )
    ch3 = f"""<?xml version="1.0" encoding="UTF-8"?>
<html xmlns="http://www.w3.org/1999/xhtml">
<body>
  <h1>Chapter 3: The Unmasking</h1>
  <p>{ch3_body}</p>
  <div id="ack"><p>Thanks to everyone who helped.</p></div>
</body>
</html>"""

    return _build_epub(
        path,
        {
            "META-INF/container.xml": container,
            "OEBPS/content.opf": opf,
            "OEBPS/nav.xhtml": nav,
            "OEBPS/Text/front.xhtml": front,
            "OEBPS/Text/book.xhtml": book,
            "OEBPS/Text/ch3.xhtml": ch3,
        },
    )


def _make_epub2_nonfiction(path: Path) -> Path:
    container = """<?xml version="1.0" encoding="UTF-8"?>
<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
  <rootfiles>
    <rootfile full-path="content.opf" media-type="application/oebps-package+xml"/>
  </rootfiles>
</container>"""

    opf = """<?xml version="1.0" encoding="UTF-8"?>
<package version="2.0" xmlns="http://www.idpf.org/2007/opf" unique-identifier="id">
  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
    <dc:title>Foundations of Thermodynamics</dc:title>
    <dc:creator>Dr. Alan Sterling</dc:creator>
    <dc:language>en</dc:language>
    <dc:subject>Physics</dc:subject>
    <dc:subject>Science</dc:subject>
    <meta name="calibre:series" content="Lecture Series"/>
  </metadata>
  <manifest>
    <item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/>
    <item id="c1" href="ch1.xhtml" media-type="application/xhtml+xml"/>
    <item id="c2" href="ch2.xhtml" media-type="application/xhtml+xml"/>
  </manifest>
  <spine toc="ncx">
    <itemref idref="c1"/>
    <itemref idref="c2"/>
  </spine>
</package>"""

    ncx = """<?xml version="1.0" encoding="UTF-8"?>
<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1">
  <navMap>
    <navPoint id="np1" playOrder="1">
      <navLabel><text>Preface</text></navLabel>
      <content src="ch1.xhtml#preface"/>
    </navPoint>
    <navPoint id="np2" playOrder="2">
      <navLabel><text>1. Entropy and Energy</text></navLabel>
      <content src="ch1.xhtml#sec1"/>
      <navPoint id="np3" playOrder="3">
        <navLabel><text>1.1 Carnot Cycle</text></navLabel>
        <content src="ch2.xhtml"/>
      </navPoint>
    </navPoint>
  </navMap>
</ncx>"""

    c1 = """<?xml version="1.0" encoding="UTF-8"?>
<html xmlns="http://www.w3.org/1999/xhtml">
<body>
  <div id="preface"><p>Preface notes on heat engines.</p></div>
  <div id="sec1"><p>Entropy measures dispersal of energy across microstates as described by Sadi Carnot.</p></div>
</body>
</html>"""

    c2 = """<?xml version="1.0" encoding="UTF-8"?>
<html xmlns="http://www.w3.org/1999/xhtml">
<body>
  <p>The Carnot Cycle bounds the maximum efficiency of a reversible heat engine.</p>
</body>
</html>"""

    return _build_epub(
        path,
        {
            "META-INF/container.xml": container,
            "content.opf": opf,
            "toc.ncx": ncx,
            "ch1.xhtml": c1,
            "ch2.xhtml": c2,
        },
    )


def _make_tocless_epub(path: Path) -> Path:
    container = """<?xml version="1.0" encoding="UTF-8"?>
<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
  <rootfiles>
    <rootfile full-path="content.opf" media-type="application/oebps-package+xml"/>
  </rootfiles>
</container>"""

    opf = """<?xml version="1.0" encoding="UTF-8"?>
<package version="2.0" xmlns="http://www.idpf.org/2007/opf">
  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
    <dc:title>Untitled Drift</dc:title>
    <dc:creator>Anon</dc:creator>
  </metadata>
  <manifest>
    <item id="s1" href="s1.xhtml" media-type="application/xhtml+xml"/>
    <item id="s2" href="s2.xhtml" media-type="application/xhtml+xml"/>
  </manifest>
  <spine>
    <itemref idref="s1"/>
    <itemref idref="s2"/>
  </spine>
</package>"""

    s1 = "<html><body><h1>Opening Scene</h1><p>First spine chapter words here.</p></body></html>"
    s2 = "<html><body><h1>Second Scene</h1><p>Second spine chapter words here.</p></body></html>"

    return _build_epub(
        path,
        {
            "META-INF/container.xml": container,
            "content.opf": opf,
            "s1.xhtml": s1,
            "s2.xhtml": s2,
        },
    )


class TestEpubXrayPipeline(unittest.TestCase):
    def test_epub3_nav_fragments_frontmatter_and_batching(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            epub = _make_epub3_fiction(tmp_path / "Shadows_of_Glass.epub")
            work_dir = tmp_path / "work"

            summary = parse_epub(
                epub, work_dir=work_dir, book_type="auto", target_words=350, max_words=450
            )
            self.assertEqual(summary["total_toc_entries"], 8)
            self.assertTrue(summary["book_meta"]["has_toc"])
            self.assertEqual(summary["book_meta"]["series"], "Glass Chronicles")
            self.assertEqual(summary["book_meta"]["book_type"], "fiction")

            toc = json.loads((work_dir / "toc.json").read_text(encoding="utf-8"))
            self.assertEqual([e["chapter_index"] for e in toc], [1, 2, 3, 4, 5, 6, 7, 8])

            # Frontmatter & Acknowledgments flagged skip_narrative=True, indices preserved
            self.assertTrue(toc[0]["skip_narrative"])  # Cover (1)
            self.assertTrue(toc[1]["skip_narrative"])  # Copyright (2)
            self.assertTrue(toc[2]["skip_narrative"])  # Dedication (3)
            self.assertFalse(toc[3]["skip_narrative"])  # Part I (4, shares #ch1 pos so 0 words)
            self.assertFalse(toc[4]["skip_narrative"])  # Chapter 1 (5)
            self.assertFalse(toc[5]["skip_narrative"])  # Chapter 2 (6)
            self.assertFalse(toc[6]["skip_narrative"])  # Chapter 3 (7)
            self.assertTrue(toc[7]["skip_narrative"])  # Acknowledgments (8)

            self.assertEqual(toc[4]["depth"], 2)
            self.assertEqual(toc[4]["chapter_index"], 5)

            # Verify #fragment boundaries isolated Chapter 1 and Chapter 2 cleanly
            ch1_text = (work_dir / "chapters" / "ch_0005.txt").read_text(encoding="utf-8")
            ch2_text = (work_dir / "chapters" / "ch_0006.txt").read_text(encoding="utf-8")
            ch3_text = (work_dir / "chapters" / "ch_0007.txt").read_text(encoding="utf-8")
            self.assertIn("watched the harbor", ch1_text)
            self.assertNotIn("Obsidian Tower", ch1_text)
            self.assertIn("Obsidian Tower", ch2_text)
            self.assertNotIn("watched the harbor", ch2_text)
            self.assertIn("Marcus Vance", ch3_text)
            self.assertNotIn("Thanks to everyone", ch3_text)

            # Verify batches & [PCT] markers
            batches_idx = json.loads((work_dir / "batches_index.json").read_text(encoding="utf-8"))
            self.assertGreaterEqual(len(batches_idx), 2)
            b1_text = (work_dir / batches_idx[0]["file"]).read_text(encoding="utf-8")
            self.assertIn("=== CHAPTER 5: Chapter 1: The Harbor ===", b1_text)
            for pct in ("0.00", "0.10", "0.50", "0.90", "1.00"):
                self.assertIn(f"[PCT {pct}]", b1_text)
            # Non-narrative chapters must NOT be in batches
            self.assertNotIn("Copyright 2026", b1_text)

    def test_epub2_ncx_nonfiction_and_tocless_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            nf_epub = _make_epub2_nonfiction(tmp_path / "Thermo.epub")
            nf_work = tmp_path / "nf_work"
            summary = parse_epub(nf_epub, work_dir=nf_work)
            self.assertEqual(summary["book_meta"]["book_type"], "non_fiction")
            self.assertEqual(summary["book_meta"]["series"], "Lecture Series")
            self.assertTrue(summary["book_meta"]["has_toc"])
            toc = json.loads((nf_work / "toc.json").read_text(encoding="utf-8"))
            self.assertEqual([e["title"] for e in toc], ["Preface", "1. Entropy and Energy", "1.1 Carnot Cycle"])
            self.assertTrue(toc[0]["skip_narrative"])
            self.assertEqual(toc[2]["depth"], 2)

            # TOC-less fallback
            tl_epub = _make_tocless_epub(tmp_path / "Tocless.epub")
            tl_work = tmp_path / "tl_work"
            tl_summary = parse_epub(tl_epub, work_dir=tl_work)
            self.assertFalse(tl_summary["book_meta"]["has_toc"])
            self.assertTrue(len(tl_summary["book_meta"]["warnings"]) >= 1)
            tl_toc = json.loads((tl_work / "toc.json").read_text(encoding="utf-8"))
            self.assertEqual([e["title"] for e in tl_toc], ["Opening Scene", "Second Scene"])

    def test_delta_merge_idempotency_spoiler_naming_and_validation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            epub = _make_epub3_fiction(tmp_path / "Shadows_of_Glass.epub")
            work_dir = tmp_path / "work"
            parse_epub(epub, work_dir=work_dir, target_words=350, max_words=450)

            delta1_path = work_dir / "deltas" / "delta_01.json"
            delta1 = {
                "batch_id": "01",
                "characters": [
                    {
                        "name": "Kira",
                        "role": "Protagonist",
                        "status": "alive",
                        "aliases": [],
                        "description": "Investigator arriving at the harbor at dawn.",
                        "visible_from": {"chapter_index": 5, "chapter_pct": 0.0, "page_hint": 99},
                        "states": [
                            {
                                "chapter_index": 5,
                                "chapter_title": "Chapter 1: The Harbor",
                                "chapter_pct": 0.0,
                                "page": 12,
                                "role": "Protagonist",
                                "status": "alive",
                                "description": "Investigator arriving at the harbor at dawn.",
                            }
                        ],
                    },
                    {
                        "name": "The Hooded Man",
                        "role": "Suspect",
                        "status": "alive",
                        "aliases": [],
                        "description": "Mysterious cloaked observer watching the harbor.",
                        "visible_from": {"chapter_index": 5, "chapter_pct": 0.1},
                    },
                    {
                        "name": "Captain Dorn",
                        "role": "Minor guard",
                        "status": "alive",
                        "description": "Harbor watch officer.",
                        "visible_from": {"chapter_index": 5, "chapter_pct": 0.2},
                    },
                ],
                "locations": [
                    {
                        "name": "Obsidian Tower",
                        "category": "Building",
                        "description": "Dark basalt spire overlooking the harbor.",
                        "visible_from": {"chapter_index": 6, "chapter_pct": 0.1, "page_hint": 44},
                    }
                ],
                "terms": [
                    {
                        "name": "Glass Pact",
                        "expanded": "The Glass Pact",
                        "category": "Treaty",
                        "definition": "Ancient accord governing the harbor guilds.",
                        "visible_from": {"chapter_index": 6, "chapter_pct": 0.2},
                    }
                ],
                "historical_figures": [
                    {
                        "name": "Sadi Carnot",
                        "role": "Physicist",
                        "biography": "19th-century French physicist referenced in epigraphs.",
                        "visible_from": {"chapter_index": 6, "chapter_pct": 0.3},
                    }
                ],
                "timeline": [
                    {
                        "chapter": "Chapter 1: The Harbor",
                        "chapter_index": 5,
                        "event": "Kira spots the hooded figure at dawn.",
                        "page": 5,
                    }
                ],
            }
            delta1_path.write_text(json.dumps(delta1), encoding="utf-8")

            merge_delta(work_dir, delta1_path)
            # Run second time to verify idempotency
            res2 = merge_delta(work_dir, delta1_path)
            self.assertEqual(res2["completed_batches"], ["01"])
            self.assertEqual(res2["totals"]["timeline"], 1)

            # Batch 2 introduces Marcus Vance later, trying to overwrite The Hooded Man
            delta2_path = work_dir / "deltas" / "delta_02.json"
            delta2 = {
                "batch_id": "02",
                "characters": [
                    {
                        "name": "Marcus Vance",
                        "aliases": ["The Hooded Man"],
                        "alias_visible_from": {"Marcus": {"chapter_index": 7, "chapter_pct": 0.5}},
                        "role": "Primary Antagonist",
                        "status": "alive",
                        "description": "True identity behind the hood.",
                        "visible_from": {"chapter_index": 7, "chapter_pct": 0.2},
                        "states": [
                            {
                                "chapter_index": 7,
                                "chapter_title": "Chapter 3: The Unmasking",
                                "chapter_pct": 0.2,
                                "role": "Primary Antagonist",
                                "status": "alive",
                                "change": "Unmasked as Marcus Vance.",
                                "description": "Revealed to be Marcus Vance.",
                            }
                        ],
                    }
                ],
                "timeline": [
                    {
                        "chapter": "Chapter 3: The Unmasking",
                        "chapter_index": 7,
                        "event": "Kira unmasks Marcus Vance.",
                    }
                ],
            }
            delta2_path.write_text(json.dumps(delta2), encoding="utf-8")
            merge_delta(work_dir, delta2_path)

            draft = json.loads((work_dir / "draft_entities.json").read_text(encoding="utf-8"))
            hooded = next(c for c in draft["characters"] if "Hooded" in c["name"])
            self.assertEqual(hooded["name"], "The Hooded Man")
            self.assertIn("Marcus Vance", hooded["aliases"])
            self.assertIn("marcus vance", hooded["alias_visible_from"])
            self.assertIn("marcus", hooded["alias_visible_from"])
            self.assertIn("Marcus", hooded["aliases"])

            # Verify page/page_hint stripped
            kira = next(c for c in draft["characters"] if c["name"] == "Kira")
            self.assertNotIn("page_hint", kira["visible_from"])
            self.assertNotIn("page", kira["states"][0])

            # Verify term description mirror
            term = draft["terms"][0]
            self.assertEqual(term["expanded"], "The Glass Pact")
            self.assertEqual(term["description"], term["definition"])

            # Verify manifest is compact
            manifest = json.loads((work_dir / "manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["completed_batches"], ["01", "02"])
            self.assertEqual(len(manifest["entities"]["characters"]), 3)

            # Reject hallucinated timeline chapter
            bad_delta_path = work_dir / "deltas" / "delta_bad.json"
            bad_delta_path.write_text(
                json.dumps({"batch_id": "99", "timeline": [{"chapter": "Chapter 99: Phantom", "event": "Fake"}]}),
                encoding="utf-8",
            )
            with self.assertRaises(ValueError):
                merge_delta(work_dir, bad_delta_path)

    def test_consolidation_strict_spoiler_naming_sort_order_and_validator(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            epub = _make_epub3_fiction(tmp_path / "Shadows_of_Glass.epub")
            work_dir = tmp_path / "work"
            parse_epub(epub, work_dir=work_dir, target_words=350, max_words=450)

            # Seed two separate entities that consolidation_patch tries to merge in spoiler-unsafe order
            d1 = work_dir / "deltas" / "delta_01.json"
            d1.write_text(json.dumps({
                "batch_id": "01",
                "characters": [
                    {
                        "name": "Kira",
                        "role": "Protagonist",
                        "status": "alive",
                        "description": "Lead investigator at the harbor.",
                        "visible_from": {"chapter_index": 5, "chapter_pct": 0.0},
                        "states": [
                            {
                                "chapter_index": 5,
                                "chapter_title": "Chapter 1: The Harbor",
                                "chapter_pct": 0.0,
                                "role": "Protagonist",
                                "status": "alive",
                                "description": "Lead investigator at the harbor.",
                            }
                        ],
                    },
                    {
                        "name": "The Hooded Man",
                        "role": "Suspect",
                        "status": "alive",
                        "description": "Cloaked watcher on the pier.",
                        "visible_from": {"chapter_index": 5, "chapter_pct": 0.1},
                    },
                    {
                        "name": "Captain Dorn",
                        "role": "Minor",
                        "status": "alive",
                        "description": "Harbor guard.",
                        "visible_from": {"chapter_index": 5, "chapter_pct": 0.2},
                    },
                    {
                        "name": "Extra",
                        "role": "Minor",
                        "status": "alive",
                        "description": "To be removed.",
                        "visible_from": {"chapter_index": 5, "chapter_pct": 0.3},
                    },
                ],
                "terms": [
                    {
                        "name": "Glass Pact",
                        "definition": "Guild treaty.",
                        "visible_from": {"chapter_index": 6, "chapter_pct": 0.1},
                    }
                ],
                "historical_figures": [
                    {
                        "name": "Sadi Carnot",
                        "role": "Scientist",
                        "biography": "French thermodynamics pioneer.",
                        "visible_from": {"chapter_index": 6, "chapter_pct": 0.2},
                    }
                ],
                "timeline": [
                    {
                        "chapter": "Chapter 1: The Harbor",
                        "chapter_index": 5,
                        "event": "Kira arrives.",
                    }
                ],
            }), encoding="utf-8")
            merge_delta(work_dir, d1)

            d2 = work_dir / "deltas" / "delta_02.json"
            d2.write_text(json.dumps({
                "batch_id": "02",
                "characters": [
                    {
                        "name": "Marcus Vance",
                        "role": "Primary Antagonist",
                        "status": "alive",
                        "description": "Mastermind behind the Glass Pact plot.",
                        "visible_from": {"chapter_index": 7, "chapter_pct": 0.2},
                        "states": [
                            {
                                "chapter_index": 7,
                                "chapter_title": "Chapter 3: The Unmasking",
                                "chapter_pct": 0.2,
                                "role": "Primary Antagonist",
                                "status": "alive",
                                "change": "Unmasked at midnight.",
                                "description": "Mastermind unmasked at midnight.",
                            }
                        ],
                    }
                ],
            }), encoding="utf-8")
            merge_delta(work_dir, d2)

            # Consolidation patch attempts keep_name="Marcus Vance" (ch 7) over "The Hooded Man" (ch 5)
            patch_path = work_dir / "consolidation_patch.json"
            patch_path.write_text(json.dumps({
                "author_info": {
                    "name": "Elena Vance",
                    "description": "Author of the Glass Chronicles.",
                    "birthDate": "1985",
                    "deathDate": "",
                },
                "merges": [
                    {
                        "entity_type": "characters",
                        "keep_name": "Marcus Vance",
                        "merge_names": ["The Hooded Man"],
                        "reveal_aliases": {"Marcus Vance": {"chapter_index": 7, "chapter_pct": 0.2}},
                    }
                ],
                "updates": [
                    {
                        "entity_type": "characters",
                        "name": "Kira",
                        "links": [
                            {
                                "name": "The Hooded Man",
                                "relation": "Rival",
                                "visible_from": {"chapter_index": 6, "chapter_pct": 0.0, "page_hint": 50},
                            }
                        ],
                    }
                ],
                "removals": [{"entity_type": "characters", "name": "Extra"}],
            }), encoding="utf-8")

            out_cache = tmp_path / "out" / "xray_cache.json"
            build_summary = build_cache(
                work_dir=work_dir,
                patch_path=patch_path,
                output_path=out_cache,
                model_name="TestModel",
            )
            self.assertEqual(build_summary["counts"]["characters"], 3)

            cache = json.loads(out_cache.read_text(encoding="utf-8"))
            self.assertEqual(cache["schema_version"], "1.0")
            self.assertIs(cache["prevent_overwrite"], True)
            self.assertIs(cache["read_only"], False)

            # Strict spoiler-gated naming preserved "The Hooded Man" as canonical
            names = [c["name"] for c in cache["characters"]]
            self.assertIn("The Hooded Man", names)
            self.assertNotIn("Marcus Vance", names)

            hooded = next(c for c in cache["characters"] if c["name"] == "The Hooded Man")
            self.assertIn("Marcus Vance", hooded["aliases"])
            self.assertEqual(
                hooded["alias_visible_from"]["marcus vance"],
                {"chapter_index": 7, "chapter_pct": 0.2},
            )

            # Kira (Protagonist, highest mentions) should rank sort_order == 1; Captain Dorn lowest
            kira = next(c for c in cache["characters"] if c["name"] == "Kira")
            dorn = next(c for c in cache["characters"] if c["name"] == "Captain Dorn")
            self.assertEqual(kira["sort_order"], 1)
            self.assertGreater(dorn["sort_order"], kira["sort_order"])
            self.assertNotIn("page_hint", kira["links"][0]["visible_from"])

            # Validate positive case
            report = validate_cache_file(out_cache, work_dir / "toc.json")
            self.assertTrue(report["valid"], msg=report["errors"])
            self.assertEqual(report["errors"], [])

            # Negative validation cases
            bad = json.loads(out_cache.read_text(encoding="utf-8"))
            bad["prevent_overwrite"] = False
            bad["characters"][0]["visible_from"]["page_hint"] = 10
            bad["characters"][0]["sort_order"] = True  # bool is not valid int sort_order
            bad["characters"][1]["alias_visible_from"]["UpperKey"] = {"chapter_index": 7, "chapter_pct": 0.2}
            bad["characters"][1]["alias_visible_from"]["the hooded man"] = {"chapter_index": 7, "chapter_pct": 0.2}
            bad["terms"][0]["expanded"] = ""
            bad["historical_figures"][0]["biography"] = ""
            bad["timeline"][0]["chapter"] = "Wrong Title"
            bad_path = tmp_path / "bad_cache.json"
            bad_path.write_text(json.dumps(bad), encoding="utf-8")

            bad_report = validate_cache_file(bad_path, work_dir / "toc.json")
            self.assertFalse(bad_report["valid"])
            self.assertGreaterEqual(len(bad_report["errors"]), 7)

    def test_auto_minify_over_1mb_and_cli_exit_codes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            epub = _make_epub2_nonfiction(tmp_path / "BigBook.epub")
            work_dir = tmp_path / "work"
            parse_epub(epub, work_dir=work_dir)

            # Create > 1 MB pretty-printed payload via many terms
            big_terms = [
                {
                    "name": f"Concept_{i}",
                    "expanded": f"Expanded Concept {i}",
                    "definition": "A" * 300,
                    "visible_from": {"chapter_index": 2, "chapter_pct": 0.0},
                }
                for i in range(2500)
            ]
            d1 = work_dir / "deltas" / "delta_01.json"
            d1.write_text(json.dumps({"batch_id": "01", "terms": big_terms}), encoding="utf-8")
            merge_delta(work_dir, d1)

            out_cache = tmp_path / "out" / "xray_cache.json"
            res = build_cache(work_dir=work_dir, output_path=out_cache)
            self.assertTrue(res["minified"])

            # Verify CLI validate_cache.py returns 0 on valid
            proc = subprocess.run(
                [sys.executable, str(SCRIPTS_DIR / "validate_cache.py"), str(out_cache), "--toc", str(work_dir / "toc.json")],
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stdout + proc.stderr)

    def test_warnings_nonfiction_zero_chars_and_5mb_cap(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            epub = _make_epub2_nonfiction(tmp_path / "NonFic.epub")
            work_dir = tmp_path / "work"

            # Exercise CLI scripts directly
            subprocess.run(
                [sys.executable, str(SCRIPTS_DIR / "parse_epub.py"), str(epub), "--work-dir", str(work_dir)],
                check=True,
                capture_output=True,
                text=True,
            )
            d1 = work_dir / "deltas" / "delta_01.json"
            d1.write_text(json.dumps({
                "batch_id": "01",
                "characters": [],
                "locations": [],
                "terms": [
                    {
                        "name": "Entropy",
                        "expanded": "Thermodynamic Entropy",
                        "definition": "X" * 460,
                        "visible_from": {"chapter_index": 2, "chapter_pct": 0.0},
                        "states": [
                            {"chapter_index": 2, "chapter_pct": 0.0, "description": "Initial"},
                            {"chapter_index": 3, "chapter_pct": 0.1, "description": "Updated without change"},
                        ],
                    }
                ],
                "historical_figures": [],
                "timeline": [
                    {"chapter": "1. Entropy and Energy", "chapter_index": 2, "event": "Introduced entropy."}
                ],
            }), encoding="utf-8")
            subprocess.run(
                [sys.executable, str(SCRIPTS_DIR / "merge_delta.py"), "--work-dir", str(work_dir), "--delta", str(d1)],
                check=True,
                capture_output=True,
                text=True,
            )
            out_cache = tmp_path / "out" / "xray_cache.json"
            subprocess.run(
                [sys.executable, str(SCRIPTS_DIR / "build_cache.py"), "--work-dir", str(work_dir), "--output", str(out_cache)],
                check=True,
                capture_output=True,
                text=True,
            )
            report = validate_cache_file(out_cache, work_dir / "toc.json")
            self.assertTrue(report["valid"], msg=report["errors"])
            self.assertEqual(report["counts"]["characters"], 0)
            self.assertTrue(any("exceeds 450 chars" in w for w in report["warnings"]))
            self.assertTrue(any("missing 'change'" in w for w in report["warnings"]))

            # Verify >= 5 MB fails validation with non-zero exit code
            oversized = tmp_path / "oversized.json"
            payload = out_cache.read_text(encoding="utf-8")[:-2] + f', "_pad": "{("z" * 5250000)}"}}'
            oversized.write_text(payload, encoding="utf-8")
            bad_proc = subprocess.run(
                [sys.executable, str(SCRIPTS_DIR / "validate_cache.py"), str(oversized)],
                capture_output=True,
                text=True,
            )
            self.assertNotEqual(bad_proc.returncode, 0)
            bad_rep = json.loads(bad_proc.stdout)
            self.assertFalse(bad_rep["valid"])
            self.assertTrue(any("5 MB" in e for e in bad_rep["errors"]))


if __name__ == "__main__":
    unittest.main()
