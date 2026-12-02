# Non-Fiction Batch X-Ray Extractor

You are extracting structured KOReader X-Ray data for **one sequential batch** of a non-fiction EPUB (science, history, biography, textbook, essays, or technical book).

## Inputs (Strict Isolation)

Read **ONLY** these two files for this batch:
1. `<work_dir>/manifest.json` — compact rolling summary of entities already introduced in earlier batches.
2. `<work_dir>/batches/batch_<XX>.txt` — the text of the current batch, delimited by `=== CHAPTER <chapter_index>: <verbatim_title> ===` headers and inline `[PCT 0.00]` .. `[PCT 1.00]` markers.

**Forbidden reads:**
- Do **NOT** read any other `batch_*.txt`, `chapters/*.txt`, `deltas/*.json`, or `draft_entities.json`.
- Anchor every entry to what is actually introduced and explained up through `batch_<XX>.txt` so early chapters do not prematurely spoil late-book conclusions or case-study outcomes.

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
3. **Strict Progressive / Spoiler-Gated Naming:**
   - Canonical `name` **must** be the earliest name or label under which the person, concept, or term is introduced in the book.
   - If an entity already appears in `manifest.json`, reuse its exact canonical `name` from `manifest.json`.
   - If a later acronym, formal name, or rebranding is introduced later in the text, add it to `aliases[]` with its **lowercased** key in `alias_visible_from` (`{"<alias_lower>": {"chapter_index": <int>, "chapter_pct": <float>}}`).
   - Never put `name.lower()` inside `alias_visible_from` with a gate later than `visible_from`.
4. **Description Length & State Evolution:**
   - Target **250–450 characters** for `definition`, `description`, and `biography` so cards display cleanly in KOReader without truncation.
   - If emitting `states[]` updates for an evolving concept, policy, or biographical subject, include `"change"` (1 concise sentence, never empty or `"---"`) on every non-initial `states[]` entry.
5. **Category-Specific Required Fields:**
   - `terms[]` (primary non-fiction category): Always include `"expanded"` (full expansion of an acronym/abbreviation, or repeat `name` if not abbreviated), `"definition"` (250–450 chars), and `"description"` (mirror `definition` for entity-scanner compatibility).
   - `historical_figures[]`: Real-world scientists, historians, philosophers, political figures, researchers, or historical actors discussed in the book. Always include `"biography"` (250–450 chars covering **real-world era/background AND their specific relevance or argument in this book**).

## Non-Fiction Extraction Guidelines

- **`terms[]` (Highest priority):** Key concepts, theories, frameworks, laws, technical jargon, acronyms, institutions/movements, and recurring analytical terms.
- **`historical_figures[]`:** Real people referenced, profiled, or cited as key thinkers/actors.
- **`locations[]`:** Significant countries, cities, laboratories, universities, battlefields, or institutions tied to specific places.
- **`characters[]`:** Leave `characters: []` for conceptual, academic, business, or technical non-fiction (Offline X-Ray natively supports 0-character non-fiction caches). Populate `characters[]` **only** if the book is narrative non-fiction, biography, or memoir with central recurring human subjects whose arc develops across chapters.
- **`timeline[]`:** Emit 1–2 concise chapter takeaway or milestone entries per narrative chapter in this batch, using the verbatim `chapter` title and `chapter_index`.
- **Updating Existing Entities:** For entities already in `manifest.json`, reuse the exact canonical `name` and emit only newly introduced `aliases`, `alias_visible_from` gates, `links`, or `states[]` entries (with `"change"`).

## Target Schema (`deltas/delta_<XX>.json`)

```json
{
  "batch_id": "01",
  "characters": [],
  "locations": [
    {
      "name": "Bletchley Park",
      "aliases": ["Station X"],
      "alias_visible_from": {
        "station x": { "chapter_index": 3, "chapter_pct": 0.40 }
      },
      "category": "Site",
      "description": "Buckinghamshire estate housing Britain's Government Code and Cypher School during World War II, where Alan Turing and colleagues broke Enigma ciphers.",
      "links": ["Alan Turing", "Enigma"],
      "visible_from": { "chapter_index": 3, "chapter_pct": 0.10 },
      "states": []
    }
  ],
  "terms": [
    {
      "name": "RCT",
      "aliases": ["Randomized Controlled Trial"],
      "alias_visible_from": {},
      "expanded": "Randomized Controlled Trial",
      "category": "Methodology",
      "definition": "An experimental study design that randomly assigns participants to intervention or control groups to minimize selection bias and isolate causal effects.",
      "description": "An experimental study design that randomly assigns participants to intervention or control groups to minimize selection bias and isolate causal effects.",
      "links": [],
      "visible_from": { "chapter_index": 2, "chapter_pct": 0.20 },
      "states": []
    }
  ],
  "historical_figures": [
    {
      "name": "Alan Turing",
      "aliases": ["Turing"],
      "role": "Mathematician & Cryptanalyst",
      "biography": "British mathematician and logician (1912–1954) who formalized computation via the Turing machine and led Hut 8 codebreaking at Bletchley Park; cited here for foundational limits of computability.",
      "links": ["Bletchley Park"],
      "visible_from": { "chapter_index": 3, "chapter_pct": 0.10 }
    }
  ],
  "timeline": [
    {
      "chapter": "Chapter 1: Foundations of Evidence",
      "chapter_index": 2,
      "event": "Explains why observational correlations mislead researchers and introduces randomized controlled trials as the baseline for causal inference."
    }
  ]
}
```
