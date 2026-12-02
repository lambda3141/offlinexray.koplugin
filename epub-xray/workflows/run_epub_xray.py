"""Antigravity run_workflow pipeline for generating KOReader Offline X-Ray caches.

Args (via `args` dict):
    epub_path (str, required): Path to the DRM-free .epub file.
    book_type (str, optional): "auto" (default), "fiction", or "non_fiction".
    work_dir (str, optional): Override working directory for intermediate files.
    output_path (str, optional): Override destination xray_cache.json path.
    model (str, optional): Model tier ("inherit", "flash_lite", "flash", "pro")
        for workflow agents and/or label passed to build_cache.py --model.
    force_reparse (bool, optional): Re-run parse_epub.py even if a checkpoint exists.
"""

import json
import subprocess
import sys
from pathlib import Path


def _resolve_epub_xray_dir() -> Path:
    candidates = []
    if "__file__" in globals():
        candidates.append(Path(__file__).resolve().parent.parent)
    candidates.extend([
        Path.cwd() / "epub-xray",
        Path.cwd(),
    ])
    for ws in globals().get("WORKSPACES", ()):
        candidates.append(Path(ws) / "epub-xray")
        candidates.append(Path(ws))

    for cand in candidates:
        if (cand / "scripts" / "parse_epub.py").is_file():
            return cand.resolve()
    raise FileNotFoundError(
        "Could not locate epub-xray/scripts/parse_epub.py from CWD or WORKSPACES."
    )


def _run_py(script_path: Path, cli_args: list[str], cwd: Path) -> str:
    cmd = [sys.executable, str(script_path), *cli_args]
    proc = subprocess.run(
        cmd,
        cwd=str(cwd),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"Command failed ({proc.returncode}): {' '.join(cmd)}\n"
            f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
        )
    return proc.stdout.strip()


def _try_parse_json(text: str):
    if not text:
        return None
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return None


def _find_existing_work_dir(epub_xray_dir: Path, epub_path: Path) -> Path | None:
    work_root = epub_xray_dir / "work"
    if not work_root.is_dir():
        return None
    resolved_epub = str(epub_path.resolve()).lower()
    for candidate in work_root.iterdir():
        if not candidate.is_dir():
            continue
        meta_file = candidate / "book_meta.json"
        manifest_file = candidate / "manifest.json"
        batches_file = candidate / "batches_index.json"
        if meta_file.is_file() and manifest_file.is_file() and batches_file.is_file():
            try:
                meta = json.loads(meta_file.read_text(encoding="utf-8"))
                meta_epub = str(Path(meta.get("epub_path", "")).resolve()).lower()
                if meta_epub == resolved_epub:
                    return candidate
            except Exception:
                continue
    return None


VALID_AGENT_MODELS = {"inherit", "flash_lite", "flash", "pro"}

BATCH_RESULT_SCHEMA = {
    "type": "object",
    "properties": {
        "batch_id": {"type": "string"},
        "delta_path": {"type": "string"},
        "characters_count": {"type": "integer"},
        "locations_count": {"type": "integer"},
        "terms_count": {"type": "integer"},
        "historical_figures_count": {"type": "integer"},
        "timeline_count": {"type": "integer"},
    },
    "required": ["batch_id", "delta_path"],
}

PATCH_RESULT_SCHEMA = {
    "type": "object",
    "properties": {
        "patch_path": {"type": "string"},
        "merges_count": {"type": "integer"},
        "updates_count": {"type": "integer"},
        "removals_count": {"type": "integer"},
    },
    "required": ["patch_path"],
}


epub_path_raw = (args.get("epub_path") or "").strip()
if not epub_path_raw:
    raise ValueError("Missing required arg: epub_path")

epub_path = Path(epub_path_raw).expanduser().resolve()
if not epub_path.is_file():
    raise FileNotFoundError(f"EPUB file not found: {epub_path}")

book_type_arg = (args.get("book_type") or "auto").strip() or "auto"
work_dir_arg = (args.get("work_dir") or "").strip()
output_path_arg = (args.get("output_path") or "").strip()
model_arg = (args.get("model") or "").strip()
force_reparse = bool(args.get("force_reparse", False))

agent_model = model_arg if model_arg in VALID_AGENT_MODELS else None

EPUB_XRAY_DIR = _resolve_epub_xray_dir()
SCRIPTS_DIR = EPUB_XRAY_DIR / "scripts"
PROMPTS_DIR = EPUB_XRAY_DIR / "prompts"

parse_script = SCRIPTS_DIR / "parse_epub.py"
merge_script = SCRIPTS_DIR / "merge_delta.py"
build_script = SCRIPTS_DIR / "build_cache.py"
validate_script = SCRIPTS_DIR / "validate_cache.py"


phase("Stage 1: Parse EPUB & Resume Check")

work_dir: Path | None = Path(work_dir_arg).expanduser().resolve() if work_dir_arg else None
can_resume = False

if not force_reparse:
    if work_dir is not None:
        can_resume = (
            (work_dir / "manifest.json").is_file()
            and (work_dir / "batches_index.json").is_file()
            and (work_dir / "book_meta.json").is_file()
        )
    else:
        existing = _find_existing_work_dir(EPUB_XRAY_DIR, epub_path)
        if existing is not None:
            work_dir = existing
            can_resume = True

if can_resume and work_dir is not None:
    log(f"Resuming existing work directory: {work_dir}")
else:
    parse_args = [str(epub_path), "--book-type", book_type_arg]
    if work_dir is not None:
        parse_args.extend(["--work-dir", str(work_dir)])
    parse_stdout = _run_py(parse_script, parse_args, EPUB_XRAY_DIR)
    parse_summary = _try_parse_json(parse_stdout) or {}
    if work_dir is None:
        if parse_summary.get("work_dir"):
            work_dir = Path(parse_summary["work_dir"]).resolve()
        elif parse_summary.get("book_slug"):
            work_dir = (EPUB_XRAY_DIR / "work" / parse_summary["book_slug"]).resolve()
        else:
            raise RuntimeError(
                f"parse_epub.py did not return work_dir or book_slug in stdout:\n{parse_stdout}"
            )
    log(f"Parsed EPUB into work directory: {work_dir}")

book_meta = json.loads((work_dir / "book_meta.json").read_text(encoding="utf-8"))
batches_index = json.loads((work_dir / "batches_index.json").read_text(encoding="utf-8"))
manifest = json.loads((work_dir / "manifest.json").read_text(encoding="utf-8"))

resolved_book_type = book_meta.get("book_type", "fiction")
if book_type_arg in ("fiction", "non_fiction"):
    resolved_book_type = book_type_arg

prompt_file = (
    PROMPTS_DIR / "batch_nonfiction.md"
    if resolved_book_type == "non_fiction"
    else PROMPTS_DIR / "batch_fiction.md"
)
batch_instructions = prompt_file.read_text(encoding="utf-8")

completed_batches = {str(b) for b in manifest.get("completed_batches", [])}
pending_batches = [
    item for item in batches_index if str(item.get("batch_id", "")) not in completed_batches
]

log(
    f"Book: {book_meta.get('title', epub_path.stem)} ({resolved_book_type}) | "
    f"Total batches: {len(batches_index)} | Pending: {len(pending_batches)}"
)


phase("Stage 2: Sequential Spoiler-Isolated Extraction")

deltas_dir = work_dir / "deltas"
deltas_dir.mkdir(parents=True, exist_ok=True)


async def _run_batch(batch_item: dict) -> dict:
    batch_id = str(batch_item["batch_id"])
    batch_rel = batch_item["file"]
    batch_path = Path(batch_rel)
    if not batch_path.is_absolute():
        candidate = work_dir / batch_path
        batch_path = candidate if candidate.is_file() else (work_dir / "batches" / batch_path.name)
    manifest_path = work_dir / "manifest.json"
    delta_path = deltas_dir / f"delta_{batch_id}.json"

    prompt = (
        f"Extract KOReader X-Ray batch {batch_id} ({resolved_book_type})\n\n"
        f"Work directory: {work_dir}\n"
        f"Batch ID: {batch_id}\n"
        f"Chapters in this batch: {batch_item.get('chapter_indices', [])}\n\n"
        f"Allowed input files (READ ONLY THESE TWO):\n"
        f"- {manifest_path}\n"
        f"- {batch_path}\n\n"
        f"Required output file:\n"
        f"- {delta_path}\n\n"
        f"Do NOT read any other batch files, chapters/*.txt, deltas/*.json, or draft_entities.json.\n"
        f"Write valid UTF-8 JSON to {delta_path} and call finish with counts and delta_path.\n\n"
        f"--- INSTRUCTIONS ---\n{batch_instructions}"
    )

    result = await agent(
        prompt=prompt,
        schema=BATCH_RESULT_SCHEMA,
        role=f"Batch {batch_id} ({resolved_book_type})",
        model=agent_model,
    )

    resolved_delta = delta_path
    if not resolved_delta.is_file() and result.get("delta_path"):
        alt = Path(result["delta_path"])
        if alt.is_file():
            resolved_delta = alt
    if not resolved_delta.is_file():
        raise FileNotFoundError(
            f"Batch {batch_id} agent finished without creating {delta_path}"
        )

    merge_out = _run_py(
        merge_script,
        [
            "--work-dir",
            str(work_dir),
            "--delta",
            str(resolved_delta),
            "--batch-id",
            batch_id,
        ],
        EPUB_XRAY_DIR,
    )
    log(f"Merged batch {batch_id}: {merge_out or 'ok'}")
    return {"batch_id": batch_id, "delta_path": str(resolved_delta), "result": result}


if pending_batches:
    batch_results = await pipeline(pending_batches, _run_batch)
else:
    batch_results = []
    log("All batches already completed; resuming at consolidation.")


phase("Stage 3: Global Consolidation & Spoiler Audit")

consolidate_instructions = (PROMPTS_DIR / "consolidate_audit.md").read_text(encoding="utf-8")
patch_path = work_dir / "consolidation_patch.json"

consolidate_prompt = (
    f"Consolidate and spoiler-audit X-Ray entities for {book_meta.get('title', epub_path.stem)}\n\n"
    f"Input files:\n"
    f"- {work_dir / 'book_meta.json'}\n"
    f"- {work_dir / 'toc.json'}\n"
    f"- {work_dir / 'draft_entities.json'}\n\n"
    f"Required output file:\n"
    f"- {patch_path}\n\n"
    f"Write valid UTF-8 JSON to {patch_path} and call finish with patch_path and counts.\n\n"
    f"--- INSTRUCTIONS ---\n{consolidate_instructions}"
)

patch_result = await agent(
    prompt=consolidate_prompt,
    schema=PATCH_RESULT_SCHEMA,
    role="Consolidate & Spoiler Audit",
    model=agent_model,
)

if not patch_path.is_file() and patch_result.get("patch_path"):
    alt_patch = Path(patch_result["patch_path"])
    if alt_patch.is_file():
        patch_path = alt_patch
if not patch_path.is_file():
    raise FileNotFoundError(f"Consolidation agent finished without creating {patch_path}")

log(f"Consolidation patch ready: {patch_path}")


phase("Stage 4: Build & Validate Cache")

build_args = ["--work-dir", str(work_dir), "--patch", str(patch_path)]
if output_path_arg:
    final_output_path = Path(output_path_arg).expanduser().resolve()
    build_args.extend(["--output", str(final_output_path)])
else:
    book_stem = book_meta.get("book_stem") or epub_path.stem
    final_output_path = (EPUB_XRAY_DIR / "output" / f"{book_stem}.sdr" / "xray_cache.json").resolve()

if model_arg:
    build_args.extend(["--model", model_arg])

build_stdout = _run_py(build_script, build_args, EPUB_XRAY_DIR)
build_summary = _try_parse_json(build_stdout) or {}
if build_summary.get("output_path"):
    final_output_path = Path(build_summary["output_path"]).resolve()
elif build_summary.get("output"):
    final_output_path = Path(build_summary["output"]).resolve()

if not final_output_path.is_file():
    raise FileNotFoundError(f"Expected built cache file not found: {final_output_path}")

validate_stdout = _run_py(
    validate_script,
    [str(final_output_path), "--toc", str(work_dir / "toc.json")],
    EPUB_XRAY_DIR,
)
log(f"Validation passed: {validate_stdout or 'OK'}")

summary = {
    "status": "ok",
    "book_title": book_meta.get("title", epub_path.stem),
    "book_type": resolved_book_type,
    "work_dir": str(work_dir),
    "output_path": str(final_output_path),
    "batches_processed_now": len(batch_results),
    "total_batches": len(batches_index),
}
log(json.dumps(summary, ensure_ascii=False))
print(json.dumps(summary, indent=2, ensure_ascii=False))
