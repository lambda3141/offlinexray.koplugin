# Global Consolidation & Spoiler Audit

You are performing the single global consolidation, deduplication, cross-linking, and spoiler audit pass over the merged draft X-Ray entities for a book.

## Inputs

Read:
1. `<work_dir>/book_meta.json`
2. `<work_dir>/toc.json`
3. `<work_dir>/draft_entities.json`

Do **not** scan raw chapter files unless resolving a specific ambiguity; work primarily from `draft_entities.json` and `book_meta.json`.

## Output File

Write a single valid UTF-8 JSON file to `<work_dir>/consolidation_patch.json`.

## Audit & Consolidation Tasks

1. **Populate `author_info`:**
   - Fill `name`, `description` (250–450 characters covering the author's background and notable works), `birthDate` (e.g., `"October 8, 1920"`), and `deathDate` (e.g., `"February 11, 1986"`, or `""` if living/unknown).
2. **Deduplicate Split Identities (`merges[]`) with Strict Spoiler-Gated Naming:**
   - Look for entities that represent the same person, place, or concept extracted under different names across batches (e.g., `"The Hooded Stranger"` in Chapter 2 and `"Marcus Vance"` in Chapter 14).
   - `keep_name` **must** be the **earliest spoiler-safe canonical name** (lowest `visible_from`).
   - Put the duplicate/later-revealed name(s) in `merge_names[]`.
   - Gate any secret or later-revealed identity in `reveal_aliases` using lowercase alias keys mapped to `{"chapter_index": <int>, "chapter_pct": <float>}` at the exact point of revelation.
   - **Rule:** Never place `keep_name.lower()` in `alias_visible_from` or `reveal_aliases` with a gate later than `visible_from`.
3. **Spoiler Audit & Description Polish (`updates[]`):**
   - Inspect early `description`, `role`, `status`, `biography`, `definition`, and `states[0]` on every entity. If any future plot twist, betrayal, true identity, or late-book outcome leaked into the early profile, rewrite it via `updates[]` so it reflects **only** what is known at `visible_from`.
   - Trim or tighten descriptions, definitions, and biographies toward **250–450 characters**.
   - Ensure every non-initial entry in `states[]` has a non-empty `"change"` field; if any state is missing `"change"` or has `"---"`, supply corrected `states_overrides` in `updates[]`.
   - Ensure every `terms[]` entry has `"expanded"`, `"definition"`, and `"description"` (mirror of `definition`).
   - Ensure every `historical_figures[]` entry has `"biography"` (including real-world era/significance **and** book relevance).
   - Ensure every key in `alias_visible_from` is **lowercased** and present in `aliases[]`.
4. **Cross-Entity Links (`updates[].links`):**
   - Add helpful `links[]` connecting related characters, locations, terms, and historical figures.
   - Use plain strings (`"Entity Name"`) for relationships obvious at introduction.
   - Use gated link objects (`{"name": "Entity Name", "relation": "Secret parentage", "visible_from": {"chapter_index": <int>, "chapter_pct": <float>}}`) for spoiler-sensitive connections.
5. **Remove Noise (`removals[]`):**
   - Remove trivial one-line extras, malformed duplicates, or non-entities (e.g., generic words mistakenly extracted as terms).
6. **Zero Forbidden Fields:**
   - **NEVER** emit `page`, `page_hint`, `ch_start_page`, `ch_end_page`, or `sort_order` anywhere in `consolidation_patch.json`.

## Target Schema (`consolidation_patch.json`)

```json
{
  "author_info": {
    "name": "Frank Herbert",
    "description": "American science-fiction author (1920–1986) best known for the 1965 novel Dune and its sequels, whose ecological, political, and religious themes reshaped modern speculative fiction.",
    "birthDate": "October 8, 1920",
    "deathDate": "February 11, 1986"
  },
  "merges": [
    {
      "entity_type": "characters",
      "keep_name": "The Hooded Stranger",
      "merge_names": ["Marcus Vance"],
      "reveal_aliases": {
        "marcus vance": { "chapter_index": 14, "chapter_pct": 0.60 }
      }
    }
  ],
  "updates": [
    {
      "entity_type": "characters",
      "name": "Paul Atreides",
      "description": "Fifteen-year-old heir of Duke Leto Atreides and Lady Jessica on Caladan, trained in Mentat logic and Bene Gesserit awareness before his house relocates to Arrakis.",
      "links": [
        "Lady Jessica",
        {
          "name": "Stilgar",
          "relation": "Fremen mentor and ally",
          "visible_from": { "chapter_index": 26, "chapter_pct": 0.15 }
        }
      ],
      "alias_visible_from": {
        "muad'dib": { "chapter_index": 26, "chapter_pct": 0.45 }
      },
      "aliases": ["Paul", "Usul", "Muad'Dib"],
      "role": "Protagonist",
      "status": "alive"
    }
  ],
  "removals": [
    {
      "entity_type": "characters",
      "name": "Unnamed Guard"
    }
  ]
}
```

Omit optional keys inside `updates[]` items when you are not changing them. Only include fields that need updates or additions.
