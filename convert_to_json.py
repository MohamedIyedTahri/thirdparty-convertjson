"""
Convert all .txt journal announcement files in D:\\rayen to structured JSON.
Uses data.json keyword dictionary to extract named fields from each document.
All field values are multi-line aware (continues collecting until blank line
or next Label : value pattern). No raw body column — everything is columns.

Output: D:\\rayen\\output.json
"""

import os
import re
import json
import glob
import unicodedata

ROOT = r"D:\rayen"
DATA_JSON = os.path.join(ROOT, "data.json")
OUTPUT = os.path.join(ROOT, "output.json")

TYPE_LABELS = {
    "SANB":  "Sociétés Anonymes",
    "SRLB":  "Sociétés à Responsabilité Limitée",
    "VEPA":  "Ventes aux Enchères Publiques",
    "SURLB": "Sociétés Unipersonnelles à Responsabilité Limitée",
    "FCCC":  "Fonds de Commerce",
    "SODB":  "Sociétés en Dissolution",
    "COPB":  "Coopératives",
    "APSB":  "Associations",
}

FILENAME_RE = re.compile(r"^(\d{4})([A-Z0-9]+?)([A-Z]{3,6})(\d+)$", re.IGNORECASE)

# Detects a line that starts a new field: "Short Label : value"
# e.g. "Capital : 14.100D."  /  "Siège social : Route de Tunis"
FIELD_START_RE = re.compile(r"^[^:\n]{2,60}\s*:\s+\S")


# ── helpers ────────────────────────────────────────────────────────────────────

def normalize(text):
    """Lowercase + strip accents for accent-insensitive matching."""
    nfkd = unicodedata.normalize("NFKD", text)
    return "".join(c for c in nfkd if not unicodedata.combining(c)).lower()


def parse_filename(stem):
    m = FILENAME_RE.match(stem)
    if not m:
        return {"year": None, "id": None, "type_code": None, "version": None, "type_label": None}
    year, doc_id, type_code, version = m.groups()
    type_code = type_code.upper()
    return {
        "year": year,
        "id": doc_id.upper(),
        "type_code": type_code,
        "type_label": TYPE_LABELS.get(type_code, type_code),
        "version": int(version),
    }


def parse_header(lines):
    """Extract ALL-CAPS category header lines from the top of the document."""
    parts = []
    for line in lines:
        s = line.strip()
        if not s:
            if parts:
                break
            continue
        if s == s.upper() and len(s) < 70 and re.search(r"[A-ZÀ-Ü]", s):
            parts.append(s)
        else:
            break
    return " / ".join(parts) if parts else None


def collect_value(lines, keyword_line_idx, inline_value):
    """
    Build the full value for a field:
      - Start with inline_value (text on the same line after the keyword)
      - Append continuation lines until:
        * a blank line (after content has started)
        * a line that looks like a new "Label : value" field
        * an ALL-CAPS section header
    Returns the joined string, or None if nothing collected.
    """
    parts = [inline_value] if inline_value else []

    for j in range(keyword_line_idx + 1, len(lines)):
        line = lines[j].strip()

        if not line:
            if parts:
                break       # end of this field's value block
            continue        # skip leading blanks before value starts

        # Stop if this line opens another field
        if FIELD_START_RE.match(line):
            break

        # Stop if ALL-CAPS section header
        if line == line.upper() and len(line) > 5 and re.search(r"[A-Z]", line):
            break

        parts.append(line)

    return " ".join(parts) if parts else None


def extract_fields(lines, fields_schema):
    """
    For each field in the schema, scan the document lines for the best
    matching keyword and collect its multi-line value.
    Longer keywords take priority (most specific match).
    First occurrence wins per field.
    """
    # Build sorted keyword list: longest first
    all_keywords = []
    for field_name, keywords in fields_schema.items():
        for kw in keywords:
            all_keywords.append((normalize(kw), field_name, kw))
    all_keywords.sort(key=lambda x: len(x[0]), reverse=True)

    found = {}   # field_name → value  (first match wins)

    for i, line in enumerate(lines):
        line_norm = normalize(line)

        for kw_norm, field_name, kw_orig in all_keywords:
            if field_name in found:
                continue

            idx = line_norm.find(kw_norm)
            if idx == -1:
                continue

            # Avoid matching inside a longer word
            before = line_norm[idx - 1] if idx > 0 else " "
            after_idx = idx + len(kw_norm)
            after_char = line_norm[after_idx] if after_idx < len(line_norm) else " "
            if before.isalpha() or after_char.isalpha():
                continue

            # Inline remainder after the keyword
            inline = line[idx + len(kw_orig):].strip()
            inline = re.sub(r"^[\s:;\-–—]+", "", inline).strip()

            value = collect_value(lines, i, inline)
            if value:
                found[field_name] = value

    return found


def detect_events(full_text, events_schema):
    """Return comma-separated event types detected in the document."""
    text_norm = normalize(full_text)
    detected = []
    for event_name, event_data in events_schema.items():
        for kw in event_data.get("keywords", []):
            if normalize(kw) in text_norm:
                detected.append(event_name)
                break
    return ", ".join(detected) if detected else None


# ── main conversion ────────────────────────────────────────────────────────────

def convert_file(filepath, fields_schema, events_schema):
    folder = os.path.basename(os.path.dirname(filepath))
    stem = os.path.splitext(os.path.basename(filepath))[0]

    with open(filepath, encoding="utf-8", errors="replace") as f:
        lines = [ln.rstrip("\n") for ln in f.readlines()]

    metadata = parse_filename(stem)

    # Reference code = last non-empty line
    non_empty = [i for i, ln in enumerate(lines) if ln.strip()]
    reference = lines[non_empty[-1]].strip() if non_empty else stem
    content_lines = lines[: non_empty[-1]] if non_empty else lines

    full_text = "\n".join(content_lines)
    category = parse_header(content_lines)
    extracted = extract_fields(content_lines, fields_schema)
    events = detect_events(full_text, events_schema)

    return {
        "filename": os.path.basename(filepath),
        "folder": folder,
        **metadata,
        "reference": reference,
        "category": category,
        "events": events,
        **extracted,          # every field as its own flat column
    }


def main():
    with open(DATA_JSON, encoding="utf-8") as f:
        schema = json.load(f)

    fields_schema = schema.get("fields", {})
    events_schema = schema.get("events", {})

    pattern = os.path.join(ROOT, "**", "*.txt")
    files = sorted(glob.glob(pattern, recursive=True))

    records = []
    errors = []

    for filepath in files:
        try:
            records.append(convert_file(filepath, fields_schema, events_schema))
        except Exception as e:
            errors.append({"file": filepath, "error": str(e)})

    result = {
        "schema_version": schema.get("schema_version", "unknown"),
        "total": len(records),
        "errors": errors,
        "records": records,
    }

    with open(OUTPUT, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)

    print(f"Done. {len(records)} records written to {OUTPUT}")
    if errors:
        print(f"  {len(errors)} errors:")
        for e in errors:
            print(f"    {e['file']}: {e['error']}")


if __name__ == "__main__":
    main()
