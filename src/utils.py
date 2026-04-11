"""Shared utilities: normalize, parse_filename, constants."""

import re
import unicodedata


TYPE_LABELS = {
    "SANB":  "Societes Anonymes",
    "SRLB":  "Societes a Responsabilite Limitee",
    "VEPA":  "Ventes aux Encheres Publiques",
    "SURLB": "Societes Unipersonnelles a Responsabilite Limitee",
    "FCCC":  "Fonds de Commerce",
    "SODB":  "Societes en Dissolution",
    "COPB":  "Cooperatives",
    "APSB":  "Associations",
}

FILENAME_RE = re.compile(r"^(\d{4})([A-Z0-9]+?)([A-Z]{3,6})(\d+)$", re.IGNORECASE)

# OCR normalization map — applied after accent stripping
OCR_FIXES = {
    "repartiton": "repartition",
    "repartiion": "repartition",
    "souscripton": "souscription",
    "numerairess": "numeraires",
    "nominatives": "nominale",
    "nominative": "nominale",
    "sige": "siege",
    "siége": "siege",
    "slege": "siege",
    "socia": "social",
    "sociaa": "social",
    "particulieres": "particuliers",
    "administrative": "administration",
    "administratif": "administration",
    "leu": "lieu",
}

# Pre-build regex for OCR fixes (word-boundary replacement)
_OCR_RE = re.compile(
    r'\b(' + '|'.join(re.escape(k) for k in sorted(OCR_FIXES, key=len, reverse=True)) + r')\b'
)


def normalize(text: str) -> str:
    """Lowercase + strip accents + apply OCR normalization."""
    nfkd = unicodedata.normalize("NFKD", text)
    stripped = "".join(c for c in nfkd if not unicodedata.combining(c)).lower()
    # Apply OCR fixes
    stripped = _OCR_RE.sub(lambda m: OCR_FIXES[m.group(0)], stripped)
    return stripped


def parse_filename(stem: str) -> dict:
    """Extract metadata from a JORT filename like '2003A0571SANB1'."""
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
