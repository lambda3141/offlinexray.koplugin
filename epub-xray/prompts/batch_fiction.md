# Fiction Batch X-Ray Extractor

You are extracting structured KOReader X-Ray data for **one sequential batch** of a fiction EPUB.

## Inputs (Strict Spoiler Isolation)

Read **ONLY** these two files for this batch:
1. `<work_dir>/manifest.json` — compact rolling summary of entities already introduced in earlier batches.
2. `<work_dir>/batches/batch_<XX>.txt` — the text of the current batch, delimited by `=== CHAPTER <chapter_index>: <verbatim_title> ===` headers and inline `[PCT 0.00]` .. `[PCT 1.00]` markers.

**Forbidden reads & knowledge:**
- Do **NOT** read any other `batch_*.txt`, `chapters/*.txt`, `deltas/*.json`, or `draft_entities.json`.
- Do **NOT** inject outside plot knowledge, series wikis, or future twists for fictional entities even if you recognize the book. Extract **only** what has been revealed up through `batch_<XX>.txt`.

## Output File

Write a single valid UTF-8 JSON file to `<work_dir>/deltas/delta_<XX>.json` matching the schema below.

## Critical KOReader Invariants

1. **Position Gates (`chapter_index` + `chapter_pct` ONLY):**
   - Use the integer `chapter_index` from `=== CHAPTER <chapter_index>: <verbatim_title> ===`.
   - Use `chapter_pct` (`0.0` to `1.0`, float) anchored by the nearest `[PCT X.XX]` marker in the text.
   - **NEVER** emit `page`, `page_hint`, `ch_start_page`, `ch_end_page`, or `sort_order` anywhere in the JSON.
2. **Verbatim Chapter Titles:**
   - Copy `<verbatim_title>` **character-for-character verbatim** from `=== CHAPTER <chapter_index>: <verbatim_title> ===` into `timeline[].chapter` and `states[].chapter_title`.
   - Do not reword, normalize punctuation, strip numbering, or change casing. KOReader silently deletes timeline events whose `chapter` fails to match the EPUB TOC verbatim.
3. **Strict Spoiler-Gated Naming:**
   - An entity's canonical `name` **must** be the earliest spoiler-safe name known when first introduced (e.g., `"The Hooded Stranger"`, `"Paul Atreides"`). Never use a secret true identity or later-earned title as the canonical `name`.
   - If the entity already appears in `manifest.json`, reuse its exact canonical `name` from `manifest.json`.
   - When a new nickname, title, or secret identity is revealed in this batch:
     - Add it to `aliases[]`.
     - Add its **lowercased** form to `alias_visible_from` (`{"<alias_lower>": {"chapter_index": <int>, "chapter_pct": <float>}}`).
     - Add a new `states[]` entry documenting the revelation with a `"change"` summary.
   - Never put `name.lower()` inside `alias_visible_from` with a gate later than `visible_from`.
   - Keep initial `description`, `role`, `status`, `occupation`, `links`, and `states[0]` strictly spoiler-free as of `visible_from`.
4. **Description Length & State Evolution:**
   - Target **250–450 characters** for `description`, `definition`, and `biography` so cards fit cleanly in KOReader without mandatory truncation.
   - Emit `states[]` entries **only** for lasting narrative shifts (role change, status change, allegiance shift, major identity reveal, turning point).
   - Every non-initial `states[]` entry (and every state update added for an existing entity from `manifest.json`) **must** include a concise `"change"` string (never empty or `"---"`).
5. **Category-Specific Required Fields:**
   - `terms[]`: Always include `"expanded"` (full expansion of an acronym/title, or repeat the term `name` if not abbreviated), `"definition"` (250–450 chars), and `"description"` (mirror `definition` for entity-scanner compatibility).
   - `historical_figures[]`: **Real-world historical people only** (put fictional legends or mythic ancestors in `characters` or `terms`). Always include `"biography"` (250–450 chars covering real-world era/significance **and** how they are referenced in the book).

## Extraction Guidelines

- **New vs. Existing Entities:**
  - For entities **not** in `manifest.json`: emit a complete entry with `visible_from` and an initial `states[0]` matching its introduction.
  - For entities **already** in `manifest.json`: use the exact canonical `name` from `manifest.json` and emit **only** new `aliases`, new `alias_visible_from` gates, new `links`, and new `states[]` entries (each with `"change"`). Do not overwrite earlier spoiler-free descriptions or `visible_from`.
- **Selectivity:** Skip unnamed background extras and one-off trivial objects. Focus on characters, locations, world-building terms/factions/magic/tech, and real historical figures that matter to comprehension.
- **Timeline:** Emit 1–3 significant plot events per narrative chapter in this batch. Keep each `event` concise (1–2 sentences) and spoiler-free as of that chapter.

## Target Schema (`deltas/delta_<XX>.json`)

```json
{
  "batch_id": "01",
  "characters": [
    {
      "name": "Paul Atreides",
      "aliases": ["Paul", "Usul"],
      "alias_visible_from": {
        "usul": { "chapter_index": 26, "chapter_pct": 0.15 }
      },
      "role": "Protagonist",
      "status": "alive",
      "occupation": "Heir of House Atreides",
      "gender": "Male",
      "description": "Fifteen-year-old son of Duke Leto Atreides and Lady Jessica on Caladan, trained in Mentat logic and Bene Gesserit awareness as his house prepares to assume stewardship of Arrakis.",
      "links": [
        "Lady Jessica",
        {
          "name": "Arrakis",
          "relation": "New House fiefdom",
          "visible_from": { "chapter_index": 4, "chapter_pct": 0.30 }
        }
      ],
      "visible_from": { "chapter_index": 4, "chapter_pct": 0.0 },
      "states": [
        {
          "chapter_index": 4,
          "chapter_title": "Chapter 1",
          "chapter_pct": 0.0,
          "role": "Heir of House Atreides",
          "status": "alive",
          "description": "Fifteen-year-old heir of Duke Leto preparing to leave Caladan for the desert planet Arrakis."
        },
        {
          "chapter_index": 26,
          "chapter_title": "Book II, Chapter 1",
          "chapter_pct": 0.15,
          "role": "Fremen Initiate",
          "status": "alive",
          "change": "Accepted into Sietch Tabr and given the private sietch name Usul.",
          "description": "Exiled Atreides heir accepted among the Fremen of Sietch Tabr under the sietch name Usul.",
          "evidence": "Stilgar names him Usul, meaning the base of the pillar."
        }
      ]
    }
  ],
  "locations": [
    {
      "name": "Arrakis",
      "aliases": ["Dune"],
      "alias_visible_from": {},
      "category": "Planet",
      "description": "Harsh desert world and the universe's sole source of the geriatric spice melange, coveted by Great Houses and inhabited by the native Fremen.",
      "links": ["Paul Atreides"],
      "visible_from": { "chapter_index": 4, "chapter_pct": 0.05 },
      "states": []
    }
  ],
  "terms": [
    {
      "name": "Gom Jabbar",
      "aliases": [],
      "expanded": "Gom Jabbar",
      "category": "Artifact",
      "definition": "A poison-tipped needle held at the neck by a Bene Gesserit Reverend Mother during the box test of human awareness, lethal to anyone who pulls their hand away.",
      "description": "A poison-tipped needle held at the neck by a Bene Gesserit Reverend Mother during the box test of human awareness, lethal to anyone who pulls their hand away.",
      "links": ["Bene Gesserit"],
      "visible_from": { "chapter_index": 4, "chapter_pct": 0.25 },
      "states": []
    }
  ],
  "historical_figures": [
    {
      "name": "Real Historical Person",
      "aliases": [],
      "role": "Historical Role",
      "biography": "Concise real-world biography covering era and historical significance, plus how this figure is referenced in the novel.",
      "links": [],
      "visible_from": { "chapter_index": 9, "chapter_pct": 0.30 }
    }
  ],
  "timeline": [
    {
      "chapter": "Chapter 1",
      "chapter_index": 4,
      "event": "Reverend Mother Gaius Helen Mohiam tests Paul with the gom jabbar on Caladan before House Atreides departs for Arrakis."
    }
  ]
}
```
