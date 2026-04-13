"""
CLI entry point: walk directories, parse documents, write structured JSON output.

Supports multiprocessing for processing millions of files.

Usage:
    python -m src.main [input_dir] [--output FILE] [--workers N]
"""

import argparse
import glob
import json
import multiprocessing as mp
import os
import re
import sys
import time
import unicodedata

from .utils import parse_filename, normalize
from .parser import parse_document
from .classifier import (
    build_label_lookup, classify_label, classify_document,
    detect_events, _build_prefix_keys,
)
from .cleaners import apply_cleaners, clean_text
from .nlp_enrichment import enrich_notice
from .structurer import structure_output


REFERENCE_REGEX = re.compile(r"^20\d{2}[A-Z0-9\-/\s]{4,}$")


def normalize_for_match(text: str) -> str:
    text = text.lower()
    text = unicodedata.normalize("NFD", text)
    text = "".join(ch for ch in text if unicodedata.category(ch) != "Mn")
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def extract_summary_sections(lines: list[str]) -> tuple[list[str], int]:
    sections: list[str] = []
    in_summary = False
    summary_end_idx = 0

    for i, line in enumerate(lines):
        stripped = line.strip()

        if normalize_for_match(stripped) == "sommaire":
            in_summary = True
            continue

        if not in_summary:
            continue

        if not stripped and sections:
            summary_end_idx = i
            break

        if stripped and len(stripped) > 3 and not re.search(r"\s\d+$", stripped):
            if not line.startswith(" " * 4):
                sections.append(stripped)

    return sections, summary_end_idx


def find_block1_start(lines: list[str], sections: list[str], summary_end_idx: int) -> int:
    if not sections or summary_end_idx == 0:
        return max(summary_end_idx, 0)

    section_norms = [normalize_for_match(section) for section in sections]
    for i in range(summary_end_idx, len(lines)):
        stripped = lines[i].strip()
        if not stripped:
            continue

        if stripped.isupper() or (len(stripped.split()) > 1 and stripped[0].isupper()):
            line_norm = normalize_for_match(stripped)
            for section_norm in section_norms:
                if section_norm in line_norm or line_norm in section_norm:
                    return i

    return summary_end_idx


def find_reference_indices(lines: list[str]) -> list[int]:
    refs = []
    for i, line in enumerate(lines):
        candidate = re.sub(r"\s+", "", line.strip())
        if REFERENCE_REGEX.match(candidate):
            refs.append(i)
    return refs


def split_notices(block1_lines: list[str]) -> list[dict]:
    notices = []
    current_lines: list[str] = []

    for line in block1_lines:
        stripped = line.strip()
        candidate = re.sub(r"\s+", "", stripped)

        if REFERENCE_REGEX.match(candidate):
            content = "\n".join(current_lines).strip()
            notices.append({"reference_code": candidate, "content": content})
            current_lines = []
        else:
            current_lines.append(line)

    if current_lines:
        content = "\n".join(current_lines).strip()
        if content:
            notices.append({"reference_code": "", "content": content})

    return notices


def organize_text(text: str) -> dict:
    lines = text.splitlines()
    sections, summary_end_idx = extract_summary_sections(lines)
    block1_start = find_block1_start(lines, sections, summary_end_idx)
    ref_indices = find_reference_indices(lines)

    if not ref_indices:
        return {"block0": {"raw_text": "\n".join(lines).strip()}, "block1": {"notices": []}, "block2": {"raw_text": ""}}

    last_ref_index = ref_indices[-1]
    block0 = "\n".join(lines[:block1_start]).strip()
    block1_lines = lines[block1_start : last_ref_index + 1]
    block2 = "\n".join(lines[last_ref_index + 1 :]).strip()
    return {
        "block0": {"raw_text": block0},
        "block1": {"notices": split_notices(block1_lines)},
        "block2": {"raw_text": block2},
    }


def load_schema(data_json_path: str) -> dict:
    """Load data.json schema."""
    with open(data_json_path, encoding="utf-8") as f:
        return json.load(f)


def process_file(args: tuple) -> dict:
    """
    Process a single .txt file → structured JSON record.

    args = (filepath, label_lookup, prefix_keys, events_schema, nlp_enabled, nlp_model)
    """
    filepath, label_lookup, prefix_keys, events_schema, nlp_enabled, nlp_model = args

    # Read file
    try:
        with open(filepath, encoding="utf-8", errors="replace") as f:
            lines = [ln.rstrip("\n") for ln in f.readlines()]
    except Exception as e:
        return {"records": [], "errors": [{"_error": str(e), "_file": filepath}]}

    raw_text = "\n".join(lines)
    cleaned_text = clean_text(raw_text)
    organized = organize_text(cleaned_text)
    notices = organized.get("block1", {}).get("notices", []) or []
    if not notices and cleaned_text:
        notices = [{"reference_code": "", "content": cleaned_text}]

    stem = os.path.splitext(os.path.basename(filepath))[0]
    folder = os.path.basename(os.path.dirname(filepath))
    filename_meta = parse_filename(stem)
    records = []
    errors = []

    for index, notice in enumerate(notices, 1):
        raw_notice = str(notice.get("content") or "").strip()
        if not raw_notice:
            continue

        notice_text = clean_text(raw_notice)
        parsed = parse_document(notice_text.splitlines())

        classified_fields = {}
        extra_fields = {}

        for label, value, line_num in parsed["fields"]:
            canonical = classify_label(label, label_lookup, prefix_keys)
            if canonical:
                if canonical not in classified_fields:
                    classified_fields[canonical] = value
            else:
                key = normalize(label).replace(" ", "_")
                if key and key not in extra_fields:
                    extra_fields[key] = value

        field_names = list(classified_fields.keys())
        doc_type = classify_document(filename_meta, parsed["header"], parsed["preamble"], field_names)
        events = detect_events(notice_text, events_schema)
        cleaned = apply_cleaners(classified_fields)
        if extra_fields:
            cleaned["_extra"] = extra_fields

        ref = str(notice.get("reference_code") or f"N{index}")
        meta = {
            "file_name": os.path.basename(filepath),
            "document_id": f"{stem}__{ref}" if ref else stem,
            "folder": folder,
            "header": parsed["header"],
            "preamble": parsed["preamble"],
            "reference": parsed["reference"],
            "doc_type": doc_type,
            "events": events,
            "year": filename_meta.get("year"),
            "type_code": filename_meta.get("type_code"),
            "type_label": filename_meta.get("type_label"),
            "version": filename_meta.get("version"),
            "notice_reference": ref,
            "notice_index": index,
        }

        event_model = enrich_notice(
            notice_text,
            doc_type=doc_type,
            events_schema=events_schema,
            enable_nlp=nlp_enabled,
            model_name=nlp_model,
        )

        try:
            record = structure_output(cleaned, doc_type, meta)
            record["event_model"] = event_model
            records.append(record)
        except Exception as exc:
            errors.append({"_error": str(exc), "_file": filepath, "_notice": ref})

    return {"records": records, "errors": errors}


def collect_files(input_dir: str) -> list[str]:
    """Find all .txt files recursively."""
    pattern = os.path.join(input_dir, "**", "*.txt")
    return sorted(glob.glob(pattern, recursive=True))


def main():
    parser = argparse.ArgumentParser(
        description="Structure-first JORT document parser"
    )
    parser.add_argument(
        "input_dir", nargs="?", default=".",
        help="Directory containing .txt files (default: current directory)"
    )
    parser.add_argument(
        "--output", "-o", default="output_structured.json",
        help="Output file path (default: output_structured.json)"
    )
    parser.add_argument(
        "--workers", "-w", type=int, default=None,
        help="Number of worker processes (default: CPU count)"
    )
    parser.add_argument(
        "--data-json", "-d", default=None,
        help="Path to data.json (default: data.json in input_dir)"
    )
    parser.add_argument(
        "--limit", "-l", type=int, default=None,
        help="Limit number of files to process (for testing)"
    )
    parser.add_argument(
        "--single", "-s", action="store_true",
        help="Single-process mode (no multiprocessing, for debugging)"
    )
    parser.add_argument(
        "--nlp",
        action="store_true",
        help="Enable spaCy-based French NLP enrichment (event modeling + entities).",
    )
    parser.add_argument(
        "--nlp-model",
        default="fr_core_news_sm",
        help="spaCy model name to use when --nlp is enabled (default: fr_core_news_sm).",
    )
    args = parser.parse_args()

    # Resolve paths
    input_dir = os.path.abspath(args.input_dir)
    data_json_path = args.data_json or os.path.join(input_dir, "data.json")
    output_path = os.path.abspath(args.output)

    if not os.path.isfile(data_json_path):
        print(f"Error: data.json not found at {data_json_path}", file=sys.stderr)
        sys.exit(1)

    # Load schema and build lookup
    print(f"Loading schema from {data_json_path}...")
    schema = load_schema(data_json_path)
    label_lookup = build_label_lookup(schema)
    prefix_keys = _build_prefix_keys(label_lookup)
    events_schema = schema.get("events", {})

    print(f"  {len(label_lookup)} label keywords loaded")

    # Collect files
    print(f"Scanning {input_dir} for .txt files...")
    files = collect_files(input_dir)
    if args.limit:
        files = files[:args.limit]

    print(f"  {len(files)} files found")
    if not files:
        print("No .txt files found. Exiting.")
        sys.exit(0)

    # Process files
    start_time = time.time()
    task_args = [
        (f, label_lookup, prefix_keys, events_schema, args.nlp, args.nlp_model)
        for f in files
    ]

    records = []
    errors = []

    if args.single or len(files) <= 10:
        # Single-process mode
        print("Processing in single-process mode...")
        for i, task in enumerate(task_args):
            result = process_file(task)
            records.extend(result.get("records", []))
            errors.extend(result.get("errors", []))
            if (i + 1) % 100 == 0:
                print(f"  {i + 1}/{len(files)} files processed...")
    else:
        # Multiprocessing mode
        workers = args.workers or mp.cpu_count()
        chunksize = max(1, min(500, len(files) // (workers * 4)))
        print(f"Processing with {workers} workers (chunksize={chunksize})...")

        with mp.Pool(processes=workers) as pool:
            for i, result in enumerate(pool.imap_unordered(process_file, task_args,
                                                            chunksize=chunksize)):
                records.extend(result.get("records", []))
                errors.extend(result.get("errors", []))
                if (i + 1) % 1000 == 0:
                    elapsed = time.time() - start_time
                    rate = (i + 1) / elapsed
                    print(f"  {i + 1}/{len(files)} files ({rate:.0f} files/sec)...")

    elapsed = time.time() - start_time

    # Write output
    print(f"Writing {len(records)} records to {output_path}...")
    output_data = {
        "schema_version": schema.get("schema_version", "unknown"),
        "parser": "structure-first-v1",
        "total": len(records),
        "errors_count": len(errors),
        "records": records,
    }
    if errors:
        output_data["errors"] = errors

    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(output_data, f, ensure_ascii=False, indent=2)

    print(f"\nDone in {elapsed:.1f}s")
    print(f"  {len(records)} records written")
    if errors:
        print(f"  {len(errors)} errors:")
        for e in errors[:10]:
            print(f"    {e.get('_file', '?')}: {e.get('_error', '?')}")
        if len(errors) > 10:
            print(f"    ... and {len(errors) - 10} more")


if __name__ == "__main__":
    main()
