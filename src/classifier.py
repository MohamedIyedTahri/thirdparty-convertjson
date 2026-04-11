"""
Label classifier and document type detector.

Maps extracted label text → canonical field names using data.json keywords.
Detects document type from filename metadata + content.
"""

import re
from .utils import normalize


def build_label_lookup(schema: dict) -> dict:
    """
    Build a lookup dict: normalized(keyword) → canonical_field_name.
    Uses both fields and flat_alias_to_canonical from data.json.
    """
    lookup = {}

    # From fields section
    fields = schema.get("fields", {})
    for field_name, keywords in fields.items():
        for kw in keywords:
            nk = normalize(kw).strip()
            if nk:
                lookup[nk] = field_name

    # From flat_alias_to_canonical (these are the primary mapping)
    aliases = schema.get("flat_alias_to_canonical", {})
    for alias, field_name in aliases.items():
        nk = normalize(alias).strip()
        if nk:
            lookup[nk] = field_name

    return lookup


def _build_prefix_keys(lookup: dict) -> list[tuple[str, str]]:
    """Pre-sort lookup keys by length descending for prefix matching."""
    return sorted(lookup.items(), key=lambda x: len(x[0]), reverse=True)


# Common French articles/prepositions that can trail labels
_TRAILING_ARTICLES = re.compile(
    r'\s+(?:de|du|des|le|la|les|en|aux|d|l|a|et|pour|dans|au)\s*$',
    re.IGNORECASE
)

# Leading articles
_LEADING_ARTICLES = re.compile(
    r'^(?:(?:le|la|les|de|du|des|un|une)\s+|(?:l\'|d\'))',
    re.IGNORECASE
)

# Leading enumeration markers like "1)", "1.", "a)", "I.", "-", "•"
_LEADING_ENUMERATION = re.compile(
    r'^(?:[\dIVXivx]+\s*[\).\-]\s*|[a-z]\s*\)\s*|[-–—•]\s*)',
    re.IGNORECASE
)


def classify_label(label: str, lookup: dict, prefix_keys: list) -> str | None:
    """
    Classify an extracted label text to a canonical field name.

    Strategy:
    1. Exact match on normalized label
    2. Strip leading articles and retry
    3. Prefix match (longest keyword that is a prefix of the label)
    4. Suffix-stripped match (remove trailing articles/prepositions)
    5. Return None if no match (caller stores in extra_fields)
    """
    norm = normalize(label).strip()
    if not norm:
        return None

    # Strip leading enumeration marker (e.g. "1) Dénomination" → "Dénomination")
    enum_stripped = _LEADING_ENUMERATION.sub('', norm).strip()
    if enum_stripped and enum_stripped != norm:
        norm = enum_stripped

    # 1. Exact match
    if norm in lookup:
        return lookup[norm]

    # 2. Strip leading articles
    stripped = _LEADING_ARTICLES.sub('', norm).strip()
    if stripped and stripped in lookup:
        return lookup[stripped]

    # 3. Prefix match: find longest keyword that the label starts with
    for key, field_name in prefix_keys:
        if len(key) < 3:
            continue  # skip very short keys to avoid false positives
        if norm.startswith(key):
            # Check that the key ends at a word boundary
            rest = norm[len(key):]
            if not rest or rest[0] in ' \t:;-–—,':
                return field_name
        if stripped and stripped.startswith(key):
            rest = stripped[len(key):]
            if not rest or rest[0] in ' \t:;-–—,':
                return field_name

    # 4. Suffix-stripped: remove trailing articles/prepositions
    trimmed = _TRAILING_ARTICLES.sub('', norm).strip()
    if trimmed and trimmed != norm:
        if trimmed in lookup:
            return lookup[trimmed]
        # Try prefix match on trimmed
        for key, field_name in prefix_keys:
            if len(key) < 3:
                continue
            if trimmed.startswith(key):
                rest = trimmed[len(key):]
                if not rest or rest[0] in ' \t:;-–—,':
                    return field_name

    return None


def classify_document(filename_meta: dict, header: str | None,
                      preamble: str | None, field_names: list[str]) -> str:
    """
    Determine document type from filename metadata and content.

    Returns one of:
        constitution_sa, constitution_sarl, constitution_suarl,
        auction, commerce_fund, cooperative, association,
        dissolution, modification, general
    """
    type_code = filename_meta.get("type_code") or ""
    version = filename_meta.get("version") or 1

    if type_code == "VEPA":
        return "auction"
    if type_code == "FCCC":
        return "commerce_fund"
    if type_code == "COPB":
        return "cooperative"
    if type_code == "APSB":
        return "association"
    if type_code == "SODB":
        return "dissolution"

    if type_code == "SANB" and version == 1:
        return "constitution_sa"
    if type_code in ("SRLB", "SURLB") and version == 1:
        return "constitution_sarl"

    if version >= 2:
        return "modification"

    # Fallback: try to detect from content
    all_text = normalize((header or "") + " " + (preamble or ""))
    if "societe anonyme" in all_text or "constitution d'une sa" in all_text:
        return "constitution_sa"
    if "responsabilite limitee" in all_text or "sarl" in all_text:
        return "constitution_sarl"
    if "vente aux encheres" in all_text:
        return "auction"
    if "fonds de commerce" in all_text:
        return "commerce_fund"

    return "general"


def detect_events(full_text: str, events_schema: dict) -> list[str]:
    """Return list of event types detected in the document text."""
    text_norm = normalize(full_text)
    detected = []
    for event_name, event_data in events_schema.items():
        for kw in event_data.get("keywords", []):
            if kw in text_norm:
                detected.append(event_name)
                break
    return detected
