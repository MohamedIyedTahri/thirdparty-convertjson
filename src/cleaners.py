"""
Value post-processors (cleaners).

Each cleaner is a pure function: str → typed value.
All regex-based, no LLM.
"""

import re


_PAGE_HEADER_RE = re.compile(
    r'^(?:-+\s*)?(?:page\s+\d+\s*-+|sommaire|traduction\s+francaise)(?:\s*-+)?$',
    re.IGNORECASE,
)
_TOC_LINE_RE = re.compile(r'^.{0,120}\.{4,}\s*\d+(?:\s*\.{2,}\s*\d+)*\s*$', re.IGNORECASE)
_COLUMN_BREAK_RE = re.compile(r'\[\s*column\s+break\s*\]', re.IGNORECASE)


def _looks_like_page_noise(line: str) -> bool:
    """Return True for boilerplate headers, TOC lines, and other page noise."""
    normalized = re.sub(r'\s+', ' ', line).strip()
    if not normalized:
        return True

    lowered = normalized.lower()
    if _PAGE_HEADER_RE.match(normalized):
        return True
    if lowered.startswith("page ") and "---" in lowered:
        return True
    if lowered.startswith("[column break]") or lowered == "column break":
        return True
    if "traduction francaise" in lowered:
        return True
    if "sommaire" in lowered and len(lowered.split()) <= 4:
        return True
    if lowered.startswith("l'admini") or lowered.startswith("l’admini"):
        return True
    if "administration decline toute responsabilite" in lowered:
        return True
    if _TOC_LINE_RE.match(normalized) and sum(ch.isdigit() for ch in normalized) >= 4:
        return True
    if normalized.count("...") >= 3 and sum(ch.isdigit() for ch in normalized) >= 2:
        return True
    return False


def clean_text(raw_text: str) -> str:
    """Normalize noisy OCR/legal text and remove page-level boilerplate."""
    if not raw_text:
        return ""

    text = raw_text.replace("\r\n", "\n").replace("\r", "\n")
    text = text.replace("\xa0", " ")
    text = _COLUMN_BREAK_RE.sub("\n", text)

    # Remove line-break hyphenation artifacts.
    text = re.sub(r"(\w)-\n(\w)", r"\1\2", text)

    # Normalize separator spacing and trailing spaces.
    text = re.sub(r"\s*[:：]\s*", ": ", text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n[ \t]+", "\n", text)

    cleaned_lines = []
    blank_run = 0
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            blank_run += 1
            if blank_run <= 1:
                cleaned_lines.append("")
            continue

        blank_run = 0
        if _looks_like_page_noise(stripped):
            continue

        cleaned_lines.append(stripped)

    text = "\n".join(cleaned_lines)
    text = re.sub(r"\n{3,}", "\n\n", text)

    return text.strip()


# ── French month names ───────────────────────────────────────────────────────

FRENCH_MONTHS = {
    "janvier": 1, "fevrier": 2, "mars": 3, "avril": 4,
    "mai": 5, "juin": 6, "juillet": 7, "aout": 8,
    "septembre": 9, "octobre": 10, "novembre": 11, "decembre": 12,
    # Common OCR variants
    "janv": 1, "fev": 2, "juil": 7, "sept": 9, "oct": 10, "nov": 11, "dec": 12,
}

# ── Tunisian cities ──────────────────────────────────────────────────────────

TUNISIAN_CITIES = {
    "tunis", "sousse", "sfax", "monastir", "bizerte", "kairouan",
    "gabes", "gafsa", "nabeul", "hammamet", "tozeur", "kebili",
    "jendouba", "beja", "kef", "siliana", "kasserine", "sidi bouzid",
    "medenine", "tataouine", "zaghouan", "ben arous", "ariana",
    "manouba", "mahdia", "hammam sousse", "hammam lif", "la marsa",
    "la goulette", "carthage", "rades", "megrine", "el kantaoui",
    "ain drahem", "tabarka", "djerba", "houmt souk", "zarzis",
    "moknine", "ksar hellal", "msaken", "kalaa kebira", "el jem",
    "sakiet eddayer", "sakiet ezzit",
}

# ── Amount pattern (Enhanced - handles more OCR variations) ──────────────────
# Matches patterns like: 980.000, 2.263.000, 15.000, 150.000DT, 153.155,000
# Also handles: non-breaking spaces, Arabic numerals, alternative separators
AMOUNT_RE = re.compile(
    r'([\d]+(?:[.\s\u00A0][\d]{3})*(?:[,.][\d]+)?)'  # number with dot/space/nbsp thousands sep
    r'\s*'
    r'(dinars?|dinar|د\.ت|د\.ت\.|dt|d\.t\.|d\s*t\.|d\b)?',  # dinars in French/Arabic (optional)
    re.IGNORECASE
)


def clean_amount(raw: str) -> dict | None:
    """
    Parse monetary amounts.
    "980.000 dinars" → {"amount": 980000, "currency": "TND"}
    "15.000 D" → {"amount": 15000, "currency": "TND"}
    """
    if not raw:
        return None

    m = AMOUNT_RE.search(raw)
    if not m:
        return None

    num_str = m.group(1)
    currency_hint = m.group(2)

    # Parse the number: dots are thousands separators, comma is decimal
    if ',' in num_str:
        # e.g. "153.155,000" → integer part "153.155", decimal "000"
        int_part, dec_part = num_str.rsplit(',', 1)
        int_part = int_part.replace('.', '').replace(' ', '')
        try:
            amount = int(int_part) + int(dec_part) / (10 ** len(dec_part))
        except ValueError:
            return None
        # If decimal is "000", it's likely Tunisian millimes notation
        if dec_part == "000":
            amount = int(int_part)
    else:
        # Dots are thousands separators
        num_clean = num_str.replace('.', '').replace(' ', '')
        try:
            amount = int(num_clean)
        except ValueError:
            return None

    # Determine currency
    currency = "TND"  # Default for Tunisian documents

    result = {"amount": amount, "currency": currency}

    # Try to extract additional info from the raw text
    raw_lower = raw.lower()
    if "divise en" in raw_lower or "divisé en" in raw_lower:
        # e.g. "15.000 D divisé en 1500 parts de 10 D"
        parts_m = re.search(r'divis[eé]\s+en\s+([\d.]+)\s+(parts?|actions?)', raw, re.IGNORECASE)
        if parts_m:
            parts_str = parts_m.group(1).replace('.', '')
            try:
                result["divided_into"] = int(parts_str)
                result["unit_type"] = parts_m.group(2).lower()
            except ValueError:
                pass

        nominal_m = re.search(r'de\s+([\d.]+)\s*(d\.?t?\.?|dinars?)', raw, re.IGNORECASE)
        if nominal_m:
            nom_str = nominal_m.group(1).replace('.', '')
            try:
                result["nominal_value"] = int(nom_str)
            except ValueError:
                pass

    return result


def clean_duration(raw: str) -> int | None:
    """Parse duration. "25 ans" → 25, "99 ans" → 99."""
    if not raw:
        return None
    m = re.search(r'(\d+)\s*ans?', raw, re.IGNORECASE)
    if m:
        return int(m.group(1))
    # Try just a bare number
    m = re.search(r'^(\d+)\s*$', raw.strip())
    if m:
        return int(m.group(1))
    return None


def clean_date(raw: str) -> str | None:
    """
    Parse French dates to ISO format.
    "26 décembre 2003" → "2003-12-26"
    "le 23 décembre 2003" → "2003-12-23"
    """
    if not raw:
        return None

    # Normalize accents for month matching
    import unicodedata
    norm = unicodedata.normalize("NFKD", raw.lower())
    norm = "".join(c for c in norm if not unicodedata.combining(c))

    # Pattern: day month_name year
    m = re.search(r'(\d{1,2})\s+(\w+)\s+(\d{4})', norm)
    if m:
        day = int(m.group(1))
        month_str = m.group(2)
        year = int(m.group(3))
        month = FRENCH_MONTHS.get(month_str)
        if month:
            return f"{year:04d}-{month:02d}-{day:02d}"

    # Pattern: dd/mm/yyyy or dd-mm-yyyy
    m = re.search(r'(\d{1,2})[/\-](\d{1,2})[/\-](\d{4})', raw)
    if m:
        day, month, year = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if 1 <= month <= 12 and 1 <= day <= 31:
            return f"{year:04d}-{month:02d}-{day:02d}"

    return None


def _normalize_city(text: str) -> str | None:
    """Find a Tunisian city name in text."""
    text_lower = text.lower().strip()
    # Try matching from longest city names first
    for city in sorted(TUNISIAN_CITIES, key=len, reverse=True):
        if city in text_lower:
            return city.title()
    return None


# ── Enhanced address extraction with street keywords ──────────────────────────
_STREET_KEYWORDS = r"""(?:
    rue|avenue|av\.?|avenue|boulevard|bd\.?|bld|
    chemin|route|cité|zone|quartier|impasse|place|
    carrefour|cour|passage|sentier|allée|esplanade|
    montée|côte|ruelle|parc|villa|lotissement|résidence|
    square|corso|cours
)"""

_ENHANCED_ADDRESS_RE = re.compile(
    rf"""
    (?P<street>
        {_STREET_KEYWORDS}\s+
        (?:[0-9]+\s+)?
        [A-Za-z\s\-'éèêàçâîôûäëïöüß]+?
    )?
    \s*[,\-\–]?\s*
    (?P<city>
        Tunis|Sfax|Sousse|Kairouan|Gabès|Bizerte|Béja|
        Gafsa|El\s+Mansoura|Nabeul|Kasserine|Médenine|Monastir|
        Sidi\s+Bouzid|Siliana|Mahdia|Jendouba|Zaghouan|Kébili
    )
    """,
    re.IGNORECASE | re.VERBOSE | re.UNICODE
)

def extract_address_enhanced(text: str) -> dict:
    """
    Extract address with better city and street detection.

    Handles:
    - Tunisian city names (Monastir, Sousse, etc.)
    - Street keywords (rue, avenue, boulevard, etc.)
    - Various separators (comma, dash, spaces)
    - Arabic labels
    """
    if not text or not isinstance(text, str):
        return {"raw": text}

    result = {"raw": text}
    text_clean = text.strip()

    # Remove common prefixes
    text_clean = re.sub(
        r'^(?:Est\s+fix[eé]\s+(?:au?|à)\s+|Siège\s+social\s*:?\s*|S\.S\.?\s*:?\s*)',
        '', text_clean, flags=re.IGNORECASE
    ).strip()

    # Try enhanced regex
    match = _ENHANCED_ADDRESS_RE.search(text_clean)
    if match:
        city = match.group("city")
        if city:
            result["city"] = city.strip().title()
            result["country"] = "Tunisia"

        street = match.group("street")
        if street:
            result["address"] = street.strip()
        else:
            # If no street found but city found, extract everything before city
            city_idx = text_clean.lower().find(city.lower())
            if city_idx > 0:
                result["address"] = text_clean[:city_idx].rstrip(' ,\\-\\–')

        return result

    # Fallback: use original city detection
    city = _normalize_city(text_clean)
    if city:
        result["city"] = city
        result["country"] = "Tunisia"
        result["address"] = text_clean

    return result


def clean_address(raw: str) -> dict:
    """
    Parse address with enhanced city/street detection.
    "17, rue de France - Sousse" → {"address": "17, rue de France", "city": "Sousse"}
    Uses improved Tunisian city and street keyword detection.
    """
    if not raw:
        return {"raw": raw}

    # Use enhanced extraction
    return extract_address_enhanced(raw)


def clean_person(raw: str) -> dict | str:
    """
    Parse person info.
    "Mohamed Moncef Bencherifa, Tunisien, domicilié au 17, rue de France - Sousse"
    → {"name": "...", "nationality": "Tunisien", "address": "17, rue de France - Sousse"}
    """
    if not raw:
        return raw

    result = {}

    # Common nationality words
    nationalities = [
        "tunisien", "tunisienne", "francais", "francaise", "français", "française",
        "algerien", "algerienne", "algérien", "algérienne",
        "libyen", "libyenne", "marocain", "marocaine",
        "italien", "italienne", "allemand", "allemande",
        "belge", "americain", "americaine",
    ]

    text = raw.strip()

    # Clean leading "Monsieur", "Madame", "M.", "Mme"
    text = re.sub(r'^(?:Monsieur|Madame|Mademoiselle|Mr?\.?|Mme\.?|Mlle\.?)\s+',
                  '', text, flags=re.IGNORECASE)

    # Find nationality
    text_lower = text.lower()
    for nat in nationalities:
        nat_lower = nat.lower()
        idx = text_lower.find(nat_lower)
        if idx > 0:
            # Before nationality = name
            name = text[:idx].rstrip(' ,\t')
            result["name"] = name

            after = text[idx + len(nat_lower):].strip(' ,\t')
            result["nationality"] = text[idx:idx + len(nat_lower)].strip()

            # After nationality: look for address
            addr_match = re.match(
                r'(?:domicili[eé]\s+(?:au?|à)\s+|demeurant\s+(?:au?|à)\s+)',
                after, re.IGNORECASE
            )
            if addr_match:
                addr_text = after[addr_match.end():].strip()
                result["address"] = addr_text
            elif after:
                result["address"] = after

            return result

    # No nationality found — just return name
    # Check if there's a comma-separated structure
    parts = text.split(',', 1)
    if len(parts) == 2 and len(parts[0].split()) <= 5:
        result["name"] = parts[0].strip()
        result["details"] = parts[1].strip()
        return result

    return text


def clean_shares(raw: str) -> dict | str:
    """
    Parse share/action info.
    "9800 actions, avec libération du tiers" → {"count": 9800, "payment_terms": "..."}
    """
    if not raw:
        return raw

    result = {}
    m = re.search(r'(\d[\d.\s]*)\s*(actions?|parts?\s*(?:sociales?)?)', raw, re.IGNORECASE)
    if m:
        count_str = m.group(1).replace('.', '').replace(' ', '')
        try:
            result["count"] = int(count_str)
        except ValueError:
            pass
        result["type"] = m.group(2).strip()

    # Payment terms
    terms_patterns = [
        r'(?:avec\s+)?lib[eé]ration\s+(?:du\s+)?(.+?)(?:\.|$)',
        r'(?:à|a)\s+lib[eé]rer\s+(?:du\s+|de\s+)?(.+?)(?:\.|$)',
    ]
    for pat in terms_patterns:
        m = re.search(pat, raw, re.IGNORECASE)
        if m:
            result["payment_terms"] = m.group(1).strip().rstrip('.')
            break

    # Nominal value within this field
    m = re.search(r'de\s+(\d[\d.]*)\s*(dinars?|d\.?t?\.?)', raw, re.IGNORECASE)
    if m:
        val = m.group(1).replace('.', '')
        try:
            result["nominal_value"] = int(val)
        except ValueError:
            pass

    if result:
        return result
    return raw


def clean_filing(raw: str) -> dict | str:
    """
    Parse filing/deposit information.
    "Guichet unique de Sousse, en date du 26 décembre 2003, sous le numéro AN27292003"
    → {"location": "Guichet unique de Sousse", "date": "2003-12-26", "number": "AN27292003"}
    """
    if not raw:
        return raw

    result = {}

    # Location: text before "en date" or first comma
    loc_m = re.match(r'^(.+?)(?:,\s*en\s+date|,\s*le\s+\d)', raw, re.IGNORECASE)
    if loc_m:
        result["location"] = loc_m.group(1).strip()

    # Date
    date = clean_date(raw)
    if date:
        result["date"] = date

    # Filing number
    num_patterns = [
        r'(?:sous\s+le\s+)?(?:num[eé]ro|n[°o]?)\s*[:.]?\s*([A-Z0-9]+\d+)',
        r'n[°o]?\s*[:.]?\s*([A-Z]?\d{4,})',
    ]
    for pat in num_patterns:
        m = re.search(pat, raw, re.IGNORECASE)
        if m:
            result["number"] = m.group(1).strip()
            break

    if result:
        return result
    return raw


def clean_boolean_text(raw: str) -> None | str:
    """
    "Aucun" / "Néant" → None
    Other text → the text itself
    """
    if not raw:
        return None
    stripped = raw.strip().rstrip('.')
    if stripped.lower() in ("aucun", "aucune", "neant", "néant", "nihil", "nul",
                            "pas d'apport en nature", "pas d'avantages",
                            "pas d'avantages particuliers"):
        return None
    return raw


def clean_nominal_value(raw: str) -> dict | str:
    """Parse nominal value. "100 dinars" → {"amount": 100, "currency": "TND"}."""
    if not raw:
        return raw
    m = re.search(r'(\d[\d.\s]*)\s*(dinars?|d\.?t?\.?)', raw, re.IGNORECASE)
    if m:
        val = m.group(1).replace('.', '').replace(' ', '')
        try:
            return {"amount": int(val), "currency": "TND"}
        except ValueError:
            pass
    return raw


# ── Junk char strip patterns for company names ──────────────────────────────
_NAME_JUNK_LEADING = '|»"\'.,;:-–—«*()[]{}_'
_NAME_JUNK_TRAILING = '.,;:-–—«»*()[]{}_'


_NAME_TRAILING_NOISE_RE = re.compile(
    r'\s+(?:'
    r'[Ee]n\s+cours\s+d[\'\u2019]?\s*\w+(?:\s+\w+)*|'       # "en cours d'augmentation"
    r'[Ss]uite\s+[aà]\s+.*$|'                                # "suite à la..."
    r'[Ss]oci[eé]t[eé](?:\s+non[\s-]?r[eé]sidente(?:\s+totalement\s+exportatrice)?)?'
    r')\s*$'
)


def clean_denomination(raw: str) -> str | None:
    """
    Strip junk characters from extracted company / commercial names.
    Used for both label-value-extracted Denomination fields AND compact-header
    name parts. Removes leading/trailing punctuation, unmatched quotes, and
    collapses whitespace. Returns None for empty / generic-only names.
    """
    if not raw or not isinstance(raw, str):
        return raw if raw else None
    name = raw.strip()
    if _looks_like_page_noise(name):
        return None
    name = re.sub(r'^_+\s*', '', name)
    name = re.sub(r'\s*_+$', '', name)
    if not re.search(r'[A-Za-zÀ-ÿ]', name):
        return None
    while name and name[0] in _NAME_JUNK_LEADING:
        name = name[1:].strip()
    while name and name[-1] in _NAME_JUNK_TRAILING:
        name = name[:-1].strip()
    # Balance quotes
    if name.count('"') == 1:
        name = name.replace('"', '').strip()
    if name.count('«') != name.count('»'):
        name = name.replace('«', '').replace('»', '').strip()
    if name.count('\u201c') != name.count('\u201d'):
        name = name.replace('\u201c', '').replace('\u201d', '').strip()
    if name.count('(') != name.count(')'):
        name = name.replace('(', '').replace(')', '').strip()
    # Strip trailing noise phrases ("en cours d'augmentation", etc.)
    prev = None
    while prev != name:
        prev = name
        name = _NAME_TRAILING_NOISE_RE.sub('', name).strip()

    # Long underscore runs are usually document separators, not part of names.
    name = re.split(r'\s*_{5,}\s*', name, maxsplit=1)[0].strip()

    # Drop journal section boilerplate that can precede the real denomination.
    name = re.sub(
        r'^(?:soci[eé]t[eé]s?\s+[àa]\s+responsabilit[eé]s?\s+limit[eé]es?\s+)+',
        '',
        name,
        flags=re.IGNORECASE,
    )
    name = re.sub(r'^(?:soci[eé]t[eé]s?\s+anonymes?\s+)+', '', name, flags=re.IGNORECASE)
    # Re-strip trailing junk after noise removal
    while name and name[-1] in _NAME_JUNK_TRAILING:
        name = name[:-1].strip()
    name = re.sub(r'\s+', ' ', name)
    if not name:
        return None
    if re.fullmatch(r'(?:Soci[eé]t[eé]|SA|SARL|SUARL|Anonyme|S\.?A\.?|S\.?A\.?R\.?L\.?)',
                    name, re.IGNORECASE):
        return None
    return name


# ══════════════════════════════════════════════════════════════════════════════
# 🔧 ENHANCED COMPANY NAME EXTRACTION (Based on Claude AI Analysis)
# ══════════════════════════════════════════════════════════════════════════════
# Pattern 1: French company names with legal forms (SARL, SA, EURL, etc.)
# Pattern 2: Arabic company names
# Pattern 3: Context-aware extraction (look at surrounding text)

_LEGAL_FORMS = r"""(?:
    SARL|SARL\s+UNIPERSONNEL|SARL-U|SARLU|
    SA|S\.?A\.?|
    SAS|S\.?A\.?S\.?|
    EURL|E\.U\.R\.?L\.?|
    SCOP|S\.?C\.?O\.?P\.?|
    SNC|S\.?N\.?C\.?|
    SCA|S\.?C\.?A\.?|
    SCI|S\.?C\.?I\.?|
    SPE|S\.?P\.?E\.?|
    SUARL|SUARL|SU|
    S\.?U\.?A\.?R\.?L\.?
)"""

# ── French company name pattern ──────────────────────────────────────────────
_FRENCH_COMPANY_RE = re.compile(
    rf"""
    (?:Raison\s+Sociale|Soci[eé]t[eé]|Dénomination\s+sociale|
       Soci[eé]t[eé]\s+de|Nom\s+commercial|Denomination|Nom)\s*[:\-\–]?\s*
    (?P<form_before>{_LEGAL_FORMS})?\s*
    (?P<name>
        (?:[\"«""''‟"'`])?
        (?:(?:[A-Z0-9][\w\s\.\-'éèêàçâîôûäëïöüßñ]+?)?(?:\s+(?:{_LEGAL_FORMS}))?)
        (?:[\"»"''‟"'`])?
    )
    """,
    re.IGNORECASE | re.VERBOSE | re.UNICODE
)

# ── Arabic company name pattern ──────────────────────────────────────────────
_ARABIC_COMPANY_RE = re.compile(
    r"""
    (?:الاسم\s+التجاري|شركة|الشركة|المؤسسة)\s*[:\-\–؛]?\s*
    (?P<name>
        [\u0600-\u06FF\u0750-\u077F\s\.\-']+?
    )
    (?:\s|$)
    """,
    re.IGNORECASE | re.VERBOSE | re.UNICODE
)

def extract_company_name_enhanced(text: str) -> str | None:
    """
    Extract company name from text using multiple strategies.

    Strategies (in order):
    1. French pattern (Raison Sociale, Société, with SARL/SA before/after)
    2. Arabic pattern (الاسم التجاري, شركة)
    3. ALL-CAPS lines (likely company names)
    4. Lines with common legal forms
    5. Fallback: longest capitalized phrase
    """
    if not text or not isinstance(text, str):
        return None

    # Strategy 1: French pattern
    match = _FRENCH_COMPANY_RE.search(text)
    if match:
        name = match.group("name").strip()
        name = clean_denomination(name)
        if name:
            return name

    # Strategy 2: Arabic pattern
    match = _ARABIC_COMPANY_RE.search(text)
    if match:
        name = match.group("name").strip()
        name = re.sub(r'[\u064B-\u0652]', '', name)  # Remove diacritics
        name = clean_denomination(name)
        if name:
            return name

    # Strategy 3: ALL-CAPS lines (likely company names)
    lines = text.split('\n')
    for line in lines:
        line_clean = line.strip()
        if len(line_clean) > 5 and line_clean.isupper():
            # Check if it looks like a company name (has letters, not too short)
            if re.search(r'[A-Z]{2,}', line_clean):
                name = clean_denomination(line_clean)
                if name and len(name) > 5:
                    return name

    # Strategy 4: Lines with legal forms
    for line in lines:
        if re.search(rf'\b({_LEGAL_FORMS})\b', line, re.IGNORECASE):
            # Extract the part before or containing the legal form
            name = re.sub(rf'\b({_LEGAL_FORMS})\b', '', line, flags=re.IGNORECASE).strip()
            name = clean_denomination(name)
            if name:
                return name

    return None


# ── Field → Cleaner mapping ─────────────────────────────────────────────────

FIELD_CLEANERS = {
    "denomination": clean_denomination,
    "nom_commercial": clean_denomination,
    "raison_sociale": clean_denomination,
    "capital_social": clean_amount,
    "capital_libere": clean_amount,
    "montant_souscrit": clean_amount,
    "valeur_nominale": clean_nominal_value,
    "duree": clean_duration,
    "siege_social": clean_address,
    "fondateurs": clean_person,
    "gerants": clean_person,
    "administrateurs": clean_person,
    "president": clean_person,
    "president_directeur_general": clean_person,
    "directeur_general": clean_person,
    "commissaires_aux_comptes": clean_person,
    "liquidateurs": clean_person,
    "representant_legal": clean_person,
    "nombre_actions": clean_shares,
    "date_lieu_depot_statuts": clean_filing,
    "depot": clean_filing,
    "date_constitution": clean_date,
    "date_debut_activite": clean_date,
    "date_cloture_exercice": clean_date,
    "apports": clean_boolean_text,
    "avantages_particuliers": clean_boolean_text,
}


def apply_cleaners(classified_fields: dict) -> dict:
    """Apply the appropriate cleaner to each field value."""
    result = {}
    for field_name, raw_value in classified_fields.items():
        cleaner = FIELD_CLEANERS.get(field_name)
        if cleaner and isinstance(raw_value, str):
            cleaned = cleaner(raw_value)
            result[field_name] = cleaned if cleaned is not None else raw_value
        else:
            result[field_name] = raw_value
    return result
