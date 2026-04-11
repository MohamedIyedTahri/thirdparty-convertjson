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
import sys
import time

from .utils import parse_filename, normalize
from .parser import parse_document
from .classifier import (
    build_label_lookup, classify_label, classify_document,
    detect_events, _build_prefix_keys,
)
from .cleaners import apply_cleaners
from .structurer import structure_output


def load_schema(data_json_path: str) -> dict:
    """Load data.json schema."""
    with open(data_json_path, encoding="utf-8") as f:
        return json.load(f)


def process_file(args: tuple) -> dict:
    """
    Process a single .txt file → structured JSON record.

    args = (filepath, label_lookup, prefix_keys, events_schema)
    """
    filepath, label_lookup, prefix_keys, events_schema = args

    # Read file
    try:
        with open(filepath, encoding="utf-8", errors="replace") as f:
            lines = [ln.rstrip("\n") for ln in f.readlines()]
    except Exception as e:
        return {"_error": str(e), "_file": filepath}

    # Parse filename
    stem = os.path.splitext(os.path.basename(filepath))[0]
    folder = os.path.basename(os.path.dirname(filepath))
    filename_meta = parse_filename(stem)

    # Step 1: Structure-first parse
    parsed = parse_document(lines)

    # Step 2: Classify labels
    classified_fields = {}
    extra_fields = {}

    for label, value, line_num in parsed["fields"]:
        canonical = classify_label(label, label_lookup, prefix_keys)
        if canonical:
            # If field already captured, keep the first occurrence
            if canonical not in classified_fields:
                classified_fields[canonical] = value
        else:
            # Unknown label → extra_fields
            key = normalize(label).replace(" ", "_")
            if key and key not in extra_fields:
                extra_fields[key] = value

    # Step 3: Detect document type
    field_names = list(classified_fields.keys())
    doc_type = classify_document(filename_meta, parsed["header"],
                                parsed["preamble"], field_names)

    # Step 4: Detect events
    full_text = "\n".join(lines)
    events = detect_events(full_text, events_schema)

    # Step 5: Apply value cleaners
    cleaned = apply_cleaners(classified_fields)

    # Add extra fields (uncleaned, they're unknown)
    if extra_fields:
        cleaned["_extra"] = extra_fields

    # Step 6: Structure into nested JSON
    meta = {
        "file_name": os.path.basename(filepath),
        "document_id": stem,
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
    }

    result = structure_output(cleaned, doc_type, meta)

    return result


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
    task_args = [(f, label_lookup, prefix_keys, events_schema) for f in files]

    records = []
    errors = []

    if args.single or len(files) <= 10:
        # Single-process mode
        print("Processing in single-process mode...")
        for i, task in enumerate(task_args):
            result = process_file(task)
            if "_error" in result:
                errors.append(result)
            else:
                records.append(result)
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
                if "_error" in result:
                    errors.append(result)
                else:
                    records.append(result)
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
