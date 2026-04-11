"""
Convert all .txt journal announcement files in D:\\rayen to structured JSON.
Uses data.json keyword dictionary to extract named fields from each document.

Context-aware extraction:
  - Detects compact header blocks vs narrative body text
  - Enforces field-type constraints (short codes vs paragraphs)
  - Filters sentence-opener false positives ("Suivant procès-verbal...")
  - Multi-paragraph collection with keyword boundary look-ahead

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

# Strip leading section numbering. Separator REQUIRED (+) after roman/digits
# to avoid eating first char of words like "Capital" (c = roman numeral).
LEADING_NUM_RE = re.compile(
    r'^(?:[ivxlc]+[\s\-./)|]+|\d+[\s\-./)|]+|\|[\s\-]+|[a-z]\)[\s]*)'
)

# Strip leading French articles
ARTICLE_RE = re.compile(r"^(?:(?:le|la|les|de|du|des|un|une)(?:\s+|$)|(?:l'|d'))")

# ── Field type constraints ────────────────────────────────────────────────────
# Fields that hold short codes/numbers — value should NOT be multi-paragraph.
# Max chars is a generous limit; anything beyond is clearly over-collection.
SHORT_VALUE_FIELDS = {
    "matricule_fiscal":     50,
    "registre_commerce":    50,
    "identifiant_unique":   50,
    "capital_social":       80,
    "capital_libere":       80,
    "montant_souscrit":     80,
    "nombre_actions":       80,
    "valeur_nominale":      60,
    "nationalite":          40,
    "duree":                60,
    "date_constitution":    60,
    "date_debut_activite":  60,
    "date_cloture_exercice":60,
    "exercice_social":      80,
    "siege_social":        200,
}

# Fields where the keyword is too generic and often appears as a regular word
# in sentences. These require a colon separator on the SAME line to be valid.
REQUIRE_SEPARATOR = {
    "suivant", "statut", "publication",
}


# ── helpers ────────────────────────────────────────────────────────────────────

def normalize(text):
    """Lowercase + strip accents for accent-insensitive matching."""
    nfkd = unicodedata.normalize("NFKD", text)
    return "".join(c for c in nfkd if not unicodedata.combining(c)).lower()


def strip_prefix(text_norm):
    """Strip leading numbering and French articles from normalized text."""
    core = LEADING_NUM_RE.sub("", text_norm).strip()
    core = ARTICLE_RE.sub("", core).strip()
    return core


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


# ── Context detection: header blocks vs body text ─────────────────────────────

def detect_zones(lines):
    """
    Classify each line as 'header' (H) or 'body' (B).

    A header zone is a COMPACT block of "Label : value" lines with NO blank
    lines between them (e.g. company details at the top of a notice).
    A blank line ALWAYS ends the header zone — everything after is body.

    This correctly distinguishes:
      - Compact: "Siège : ...\\nRCB : ...\\nM.F : ..." (header, single-line fields)
      - Spaced:  "Siège : ...\\n\\nObjet : ...\\n\\n" (body, multi-line fields)
    """
    n = len(lines)
    zones = ["B"] * n

    def is_header_line(s):
        """A compact header line: short label (≤5 words) followed by ':'"""
        s = s.strip()
        if not s or len(s) > 80:
            return False
        colon_pos = s.find(":")
        if colon_pos < 0:
            return False
        label = s[:colon_pos].strip()
        if not label:
            return False
        word_count = len(label.split())
        return word_count <= 5 and len(label) <= 50

    # Pass 1: find runs of consecutive non-blank lines where ≥2 are header-like
    # Only these runs qualify as header zones.
    i = 0
    while i < n:
        s = lines[i].strip()
        if not s:
            i += 1
            continue

        # Start of a non-blank run — scan ahead
        run_start = i
        run_lines = []  # (line_idx, is_header_like)
        while i < n and lines[i].strip():
            run_lines.append((i, is_header_line(lines[i].strip())))
            i += 1

        # Count consecutive header-like lines in this run
        header_count = sum(1 for _, h in run_lines if h)
        if header_count < 2:
            continue  # not enough colon-lines to be a header block

        # Mark header sub-block: skip leading non-header lines, then mark
        # each header-like line + up to 1 short continuation line.
        # Find first header line in the run
        first_h = None
        for ri, (idx, is_h) in enumerate(run_lines):
            if is_h:
                first_h = ri
                break
        if first_h is None:
            continue

        prev_was_h = False
        for idx, is_h in run_lines[first_h:]:
            if is_h:
                zones[idx] = "H"
                prev_was_h = True
            elif prev_was_h and len(lines[idx].strip()) < 50:
                zones[idx] = "H"  # continuation (e.g. address 2nd line)
                prev_was_h = False
            else:
                break  # non-header line → rest of run is body

    return zones


# ── Keyword boundary set ──────────────────────────────────────────────────────

def build_keyword_boundary_set(fields_schema, sections_schema=None):
    """Build a set of all normalized keywords for boundary detection."""
    kw_set = set()
    for keywords in fields_schema.values():
        for kw in keywords:
            kw_set.add(normalize(kw))
    if sections_schema:
        for keywords in sections_schema.values():
            for kw in keywords:
                kw_set.add(normalize(kw))
    return kw_set


# ── Field boundary detection ─────────────────────────────────────────────────

def is_field_boundary(line, kw_boundary_set):
    """
    Return True if `line` looks like the start of a new field.
    Only uses known keywords from data.json — no generic "Label : value" regex.
    """
    stripped = line.strip()
    if not stripped:
        return False

    # 1. ALL-CAPS header (but not short abbreviations like "M.F")
    if (stripped == stripped.upper() and len(stripped) > 5
            and re.search(r"[A-Z]", stripped)
            and not re.match(r"^[A-Z.]+\s*:", stripped)):
        return True

    # 2. Known keyword near start + separator
    line_norm = normalize(stripped)
    core = strip_prefix(line_norm)

    for kw in kw_boundary_set:
        if len(kw) < 2:
            continue
        if core.startswith(kw):
            rest = core[len(kw):]
            if (re.match(r"\s*[:;\-\u2013\u2014]", rest) or rest == ""
                    or re.match(r"\s+\d", rest)
                    or re.match(r"\s+n[°o]", rest)):
                return True

    return False


# ── Value collection ──────────────────────────────────────────────────────────

def collect_value(lines, keyword_line_idx, inline_value, kw_boundary_set,
                  zones, field_name):
    """
    Build the full value for a field.

    Context-aware:
      - In a HEADER zone: single-line only (compact block, no continuation)
      - In a BODY zone: multi-paragraph with look-ahead across blank lines
      - SHORT_VALUE_FIELDS: truncate to max length
    """
    is_header = zones[keyword_line_idx] == "H"
    max_len = SHORT_VALUE_FIELDS.get(field_name)

    parts = [inline_value] if inline_value else []

    # Short code fields (≤80 chars): if inline already has a real value (contains
    # digits), return immediately. e.g. "M.F : 28378E" → "28378E", done.
    # Skips stray prepositions like "à" from split labels "capital social à\nsouscrire".
    # Not applied to longer fields like siege_social (200) where values span lines.
    if max_len and max_len <= 80 and inline_value and re.search(r"\d", inline_value):
        return inline_value

    # In header zone: single-line collection, stop at blank or next "Label :"
    if is_header:
        for j in range(keyword_line_idx + 1, len(lines)):
            line = lines[j].strip()
            if not line:
                break
            if is_field_boundary(line, kw_boundary_set):
                break
            if ":" in line and len(line) < 80:
                break
            parts.append(line)
        value = " ".join(parts) if parts else None
        if value and max_len:
            value = value[:max_len].rstrip()
        return value

    # Body zone: multi-paragraph collection
    j = keyword_line_idx + 1
    while j < len(lines):
        line = lines[j].strip()

        if not line:
            if not parts:
                j += 1
                continue  # skip leading blanks

            # Look ahead past blank lines
            k = j + 1
            while k < len(lines) and not lines[k].strip():
                k += 1

            if k >= len(lines):
                break

            next_content = lines[k].strip()
            if is_field_boundary(next_content, kw_boundary_set):
                break

            # Try joining next 2 lines for split labels
            if k + 1 < len(lines) and lines[k + 1].strip():
                joined = next_content + " " + lines[k + 1].strip()
                if is_field_boundary(joined, kw_boundary_set):
                    break

            j += 1
            continue

        if is_field_boundary(line, kw_boundary_set):
            break

        parts.append(line)
        j += 1

    value = " ".join(parts) if parts else None

    # Apply max-length constraint for short-value fields
    if value and max_len and len(value) > max_len:
        # Truncate intelligently: at sentence or phrase boundary
        truncated = value[:max_len]
        # Try to cut at last period or comma within limit
        last_period = truncated.rfind(".")
        last_comma = truncated.rfind(",")
        cut = max(last_period, last_comma)
        if cut > max_len // 2:
            value = truncated[:cut + 1].rstrip()
        else:
            value = truncated.rstrip()

    return value


# ── Field extraction ──────────────────────────────────────────────────────────

def extract_fields(lines, fields_schema, sections_schema=None):
    """
    Context-aware field extraction:
      - Detects header vs body zones
      - Respects field-type constraints
      - Filters sentence-opener false positives
    """
    all_keywords = []
    for field_name, keywords in fields_schema.items():
        for kw in keywords:
            all_keywords.append((normalize(kw), field_name, kw))
    all_keywords.sort(key=lambda x: len(x[0]), reverse=True)

    kw_boundary_set = build_keyword_boundary_set(fields_schema, sections_schema)
    zones = detect_zones(lines)

    found = {}

    for i, line in enumerate(lines):
        line_norm = normalize(line)
        line_stripped = line.strip()

        for kw_norm, field_name, kw_orig in all_keywords:
            if field_name in found:
                continue

            idx = line_norm.find(kw_norm)
            if idx == -1:
                continue

            # Word boundary check
            before = line_norm[idx - 1] if idx > 0 else " "
            after_idx = idx + len(kw_norm)
            after_char = line_norm[after_idx] if after_idx < len(line_norm) else " "
            if before.isalpha() or after_char.isalpha():
                continue

            # Position guard: reject keywords buried mid-sentence
            prefix = line_norm[:idx].strip()
            prefix_core = strip_prefix(prefix)
            if len(prefix_core) > 10:
                continue
            if len(kw_norm) <= 6 and len(prefix_core) > 0:
                continue

            # Sentence-opener filter: generic keywords need a colon on the line
            if field_name in REQUIRE_SEPARATOR:
                remainder_after_kw = line_stripped[idx + len(kw_orig):]
                if ":" not in remainder_after_kw:
                    continue

            # Inline remainder after the keyword
            inline = line[idx + len(kw_orig):].strip()
            inline = re.sub(r"^[\s:;\-\u2013\u2014]+", "", inline).strip()

            value = collect_value(lines, i, inline, kw_boundary_set,
                                 zones, field_name)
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

def convert_file(filepath, fields_schema, events_schema, sections_schema=None):
    folder = os.path.basename(os.path.dirname(filepath))
    stem = os.path.splitext(os.path.basename(filepath))[0]

    with open(filepath, encoding="utf-8", errors="replace") as f:
        lines = [ln.rstrip("\n") for ln in f.readlines()]

    metadata = parse_filename(stem)

    non_empty = [i for i, ln in enumerate(lines) if ln.strip()]
    reference = lines[non_empty[-1]].strip() if non_empty else stem
    content_lines = lines[: non_empty[-1]] if non_empty else lines

    full_text = "\n".join(content_lines)
    category = parse_header(content_lines)
    extracted = extract_fields(content_lines, fields_schema, sections_schema)
    events = detect_events(full_text, events_schema)

    return {
        "filename": os.path.basename(filepath),
        "folder": folder,
        **metadata,
        "reference": reference,
        "category": category,
        "events": events,
        **extracted,
    }


def main():
    with open(DATA_JSON, encoding="utf-8") as f:
        schema = json.load(f)

    fields_schema = schema.get("fields", {})
    events_schema = schema.get("events", {})
    sections_schema = schema.get("sections", {})

    pattern = os.path.join(ROOT, "**", "*.txt")
    files = sorted(glob.glob(pattern, recursive=True))

    records = []
    errors = []

    for filepath in files:
        try:
            records.append(convert_file(filepath, fields_schema, events_schema, sections_schema))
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
