"""
Structure-first document parser.

Handles three document structures:
1. Well-structured: paragraphs separated by blank lines with Label : Value
2. Compact header: line-by-line block at top (company, form, capital, address, RC, MF)
3. No-blank-line: consecutive lines with colons, no blank separators

Algorithm:
1. Extract reference (last line = document ID)
2. Extract ALL-CAPS header
3. Detect and parse compact header block (company info before narrative)
4. Parse remaining paragraphs for Label : Value pairs
5. Fallback: line-by-line colon scan for no-blank-line documents
"""

import re
import unicodedata

from .cleaners import TUNISIAN_CITIES, clean_denomination


def _strip_accents_lower(text: str) -> str:
    """Lowercase and strip accents (for event-word matching)."""
    nfkd = unicodedata.normalize("NFKD", text)
    return "".join(c for c in nfkd if not unicodedata.combining(c)).lower()


# ── Narrative start indicators ───────────────────────────────────────────────
# These phrases signal the end of the compact header and start of narrative body.
NARRATIVE_START_RE = re.compile(
    r'^(?:\d+\s*[-\.\)]\s*)?'   # optional leading "1-", "1.", "1)"
    r'(?:'
    r'suivant\b|par\s+d[eé]cision|par\s+d[eé]lib[eé]ration|aux\s+termes|'
    r'il\s+appert|il\s+r[eé]sulte|'
    r'en\s+vertu|messieurs\s+et|il\s+a\s+[eé]t[eé]|de\s+l[\'\u2019]acte|'
    r'par\s+acte|a\s+la\s+demande|sur\s+la\s+demande|en\s+application|'
    r'par\s+jugement|en\s+ex[eé]cution|les\s+oppositions|cet\s+avis|'
    r'les\s+soussign[eé]s|nous\s+soussign[eé]s|'
    r'a\s+l[\'\u2019]avis|a\s+ajouter|ajouter\s+(?:le|[aà]|au)\b|'
    r'd[eé]p[oô]t\s+l[eé]gal\b|'
    r'suite\s+[aà]\s+la\s+d[eé]cision|'
    r'du\s+proc[eè]s[\-\s]verbal|'
    r"par\s+ces\s+motifs|"
    r"il\s+est\s+constat[eé]|"
    r"les\s+associ[eé]s\s+(?:de|ont)|"
    r"l[\'\u2019]assembl[eé]e\s+g[eé]n[eé]rale\s+(?:a\s+d[eé]cid[eé]|du\s+\d|tenue)"
    r')',
    re.IGNORECASE
)

# ── Legal form patterns ──────────────────────────────────────────────────────
LEGAL_FORM_RE = re.compile(
    r'(?:^|\b)'
    r'(S\.?A\.?R\.?L\.?|SARL|S\.?A\.?\b|SA\b|SUARL|S\.?U\.?A\.?R\.?L\.?|'
    r'Soci[eé]t[eé]\s+anonyme|'
    r'Soci[eé]t[eé]\s+[àa]\s+responsabilit[eé]\s+limit[eé]e|'
    r'Soci[eé]t[eé]\s+unipersonnelle)'
    r'(?:\s|$|,|\b)',
    re.IGNORECASE
)

# ── Capital on a line ────────────────────────────────────────────────────────
CAPITAL_LINE_RE = re.compile(
    r'(?:au\s+)?capital\s+(?:social\s+)?(?:de\s+|:\s*)?'
    r'([\d][\d.\s,]*)\s*'
    r'(dinars?|d\.?t?\.?|d\b)',
    re.IGNORECASE
)

# ── RC pattern ───────────────────────────────────────────────────────────────
RC_LINE_RE = re.compile(
    r'(?:R\.?C\.?[SB]?\s*(?::\s*|n[°o]\s*|\b)|Registre\s+de\s+commerce\s*:?\s*)'
    r'(?:n[°o]\s*)?'
    r'([A-Z]?\d[\w/]*\d)',
    re.IGNORECASE
)

# ── MF pattern ───────────────────────────────────────────────────────────────
MF_LINE_RE = re.compile(
    r'(?:M\.?F\.?\s*:?\s*|Matricule\s+fiscal[e]?\s*:?\s*)'
    r'([A-Z0-9][\w/]+)',
    re.IGNORECASE
)

# ── Siège social line ────────────────────────────────────────────────────────
SIEGE_RE = re.compile(
    r'^Si[eèé]ge\s*=?\s*(?:social[e]?)?\s*:?\s*(.*)',
    re.IGNORECASE
)


def is_allcaps_header(text: str) -> bool:
    """True if text looks like an ALL-CAPS section header."""
    s = text.strip()
    if not s or len(s) < 3:
        return False
    alpha_chars = [c for c in s if c.isalpha()]
    if not alpha_chars:
        return False
    return all(c.isupper() or not c.isalpha() for c in s)


# ALL-CAPS section headers (not company names — bulletins of JORT)
ALLCAPS_SECTION_WORDS = {
    'REPUBLIQUE', 'REPUBLIQUE', 'MINISTERE', 'MINISTÈRE', 'TRIBUNAL',
    'JOURNAL', 'OFFICIEL', 'AVIS', 'JORT', 'PREMIERE', 'PREMIÈRE',
    'INSTANCE', 'COUR', 'CONVOCATIONS', 'CONVOCATION', 'HOMOLOGATION',
    'RESOLUTIONS', 'NOTICE', 'NOTIFICATION', 'AUTRES', 'SOCIETES',
    'SOCIÉTÉS', 'ANONYMES', 'ACTES', 'JUDICIAIRES', 'VENTES', 'ENCHERES',
    'ENCHÈRES', 'PUBLIQUES', 'FONDS', 'COMMERCE', 'NOMINATION',
    'PROROGATION', 'RADIATION', 'CESSION', 'MODIFICATION',
    'MODIFICATIONS', 'ASSEMBLEES', 'ASSEMBLÉES', 'DISSOLUTION',
    'LIQUIDATION', 'CONSTITUTION', 'CONSTITUTIONS', 'FUSION',
    'TRANSFORMATION', 'SCISSION', 'ABSORPTION', 'REGLEMENT',
    'RÈGLEMENT', 'JUDICIAIRE', 'UNIPERSONELLES', 'UNIPERSONNELLES',
    'LIMITEE', 'LIMITÉE', 'RESPONSABILITE', 'RESPONSABILITÉ',
    'COOPERATIVES', 'COOPÉRATIVES', 'ASSOCIATIONS',
}


LEGAL_FORM_MARKER_RE = re.compile(
    r'\b(S\.?A\.?R\.?L\.?|SARL|S\.?A\.?\b|SA\b|SUARL|S\.?U\.?A\.?R\.?L\.?|'
    r'Soci[eé]t[eé]|SICAV|SICAF|EURL|S\.?N\.?C\.?|SNC)\b',
    re.IGNORECASE
)


# ── Address fragment detection ─────────────────────────────────────────────
# Street/place keywords that typically head an address line
_STREET_KEYWORD_RE = re.compile(
    r'\b(rue|avenue|av\.?|boulevard|bd\.?|route|rte\.?|place|'
    r'cit[eé]|zone|immeuble|imm\.?|r[eé]sidence|quartier|km|'
    r'lotissement|villa|impasse|ruelle|all[eé]e|berges?|lac)\b',
    re.IGNORECASE
)
# Tunisian place-name prefixes (small towns not in TUNISIAN_CITIES)
_TUNISIAN_PLACE_PREFIX_RE = re.compile(
    r'\b(Menzel|Sidi|Bir|Borj|Hammam|Cit[eé]|Beni|Oued|Ksar|El\s+|La\s+'
    r'|Sakiet|Ez[\s-]?|Ech[\s-]?|Raoued|Charguia|Lafayette|Montplaisir|'
    r'Mutuelleville|Ennasr|Mourouj|Bardo|Lamta|Zarzouna|Teboulba|'
    r'Jemmal|Bembla|Moknine|Rades|Ezzahra|Megrine|Bouhsina|Sahloul|'
    r'Khzema|Akouda|Enfidha|Hergla|Chebba|Mahres|Thyna|Bouzid|'
    r'Gammarth|Marsa|Goulette|Carthage|Tebourba|Fouchana|Mornaguia|'
    r'Z\.I\.|ZI\s+|Dar\s+Chaabane|Korba|Kelibia|K[eé]libia|Takelsa|'
    r'Soliman|Grombalia|Menzah|Mehdia|Mahdia)\b'
)
_POSTAL_CODE_RE = re.compile(r'\b\d{4}\b')


def _looks_like_address_fragment(s: str) -> bool:
    """True if a line looks like an address or address continuation."""
    if not s:
        return False
    s = s.strip()
    if len(s) > 150:
        return False
    # Has legal form marker → it's a company name, not an address
    if LEGAL_FORM_MARKER_RE.search(s):
        return False
    # Starts with digit (street number)
    if re.match(r'^\s*\d', s):
        return True
    # Starts with a street keyword
    if re.match(
        r'^(?:Rue|Avenue|Av\.?|Boulevard|Bd\.?|Route|Rte\.?|Place|'
        r'Immeuble|Imm\.?|R[eé]sidence|Quartier|Lotissement|Villa|'
        r'Impasse|All[eé]e|Zone|Z\.I\.|Cit[eé])\b',
        s, re.IGNORECASE
    ):
        return True
    # Has 4-digit postal code
    if _POSTAL_CODE_RE.search(s):
        return True
    # Short-to-medium line with Tunisian place prefix (Menzel X - Y)
    if len(s.split()) <= 6 and _TUNISIAN_PLACE_PREFIX_RE.search(s):
        return True
    # Short line that is a Tunisian city (≤ 4 tokens, city keyword present,
    # no street keyword → bare city tail like "Zarzouna" or "Menzel Yahia - Kélibia")
    from .cleaners import TUNISIAN_CITIES
    s_lower = s.lower()
    if len(s.split()) <= 4 and any(c in s_lower for c in TUNISIAN_CITIES):
        if not _STREET_KEYWORD_RE.search(s):
            return True
    return False


# Word-number capital pattern: "capital de deux cent mille dinars"
_WORD_NUMBER_CAPITAL_RE = re.compile(
    r'(?:au\s+)?capital\s+(?:social\s+)?(?:de\s+|:\s*)?'
    r'([a-zàâçéèêëîïôûùüÿñ\s\-]+?(?:mille|cent|million|milliard)s?'
    r'[a-zàâçéèêëîïôûùüÿñ\s\-]*?)'
    r'\s*(dinars?|d\.?t?\.?|d\b)',
    re.IGNORECASE
)
# Word-number capital prefix (when "dinars" may be on a following line)
_WORD_CAPITAL_PREFIX_RE = re.compile(
    r'^(?:au\s+)?capital\s+(?:social\s+)?(?:de\s+)?'
    r'[a-zàâçéèêëîïôûùüÿñ\s\-]*'
    r'(?:mille|cent|million|milliard)s?',
    re.IGNORECASE
)


def _is_section_header_line(s: str) -> bool:
    """True if s is an ALL-CAPS section header with no legal-form marker."""
    if not is_allcaps_header(s):
        return False
    if len(s) < 4:
        return False
    words = re.findall(r'[A-Za-zÀ-ÿ]+', s)
    if not words:
        return False
    # If it contains a legal form marker (SA, SARL, etc.), keep it
    if LEGAL_FORM_MARKER_RE.search(s):
        return False
    # If ALL alphabetic tokens are in the section-word blocklist, it's a header
    matches = sum(
        1 for w in words if w.upper() in ALLCAPS_SECTION_WORDS
    )
    if matches >= len(words) * 0.5 or matches >= 1 and len(words) <= 3:
        return True
    return False


def _clean_company_name(name: str) -> str:
    """Strip junk characters from extracted company names. Delegates to cleaners.clean_denomination."""
    cleaned = clean_denomination(name)
    return cleaned or ""


def _is_narrative_start(line: str) -> bool:
    """True if line looks like the start of a narrative paragraph."""
    return bool(NARRATIVE_START_RE.match(line.strip()))


def _split_paragraphs(lines: list[str]) -> list[tuple[list[str], int]]:
    """Split lines into paragraphs (groups of consecutive non-blank lines)."""
    paragraphs = []
    current = []
    start = 0
    for i, line in enumerate(lines):
        if line.strip():
            if not current:
                start = i
            current.append(line.strip())
        else:
            if current:
                paragraphs.append((current, start))
                current = []
    if current:
        paragraphs.append((current, start))
    return paragraphs


def _looks_like_compact_header_para(para_lines: list[str]) -> bool:
    """True if a paragraph contains compact-header patterns (capital, RC, MF, etc.)."""
    if not para_lines:
        return False
    for line in para_lines:
        s = line.strip()
        if not s:
            continue
        if CAPITAL_LINE_RE.search(s):
            return True
        if SIEGE_RE.match(s):
            return True
        if RC_LINE_RE.search(s):
            return True
        if MF_LINE_RE.search(s):
            return True
        # Standalone legal form line
        if re.match(
            r'^(Soci[eé]t[eé]\s+anonyme|Soci[eé]t[eé]\s+[àa]\s+responsabilit[eé]|'
            r'S\.?A\.?R\.?L\.?\s*$|SARL\s*$|SA\s*$|SUARL\s*$)',
            s, re.IGNORECASE
        ):
            return True
        # form_name2 pattern: "X — SARL"
        if re.match(r'.+?\s*[-–—]\s*(?:SARL|SA|SUARL)\s*$', s, re.IGNORECASE):
            return True
    return False


_SENTENCE_BOUNDARY_RE = re.compile(r'[.;]\s+(?=[A-ZÀ-ŸÉ])')


def _find_label_value_split(paragraph_text: str) -> tuple[str, str] | None:
    """Find the label:value split in a paragraph text."""
    i = 0
    label_start = 0
    while i < len(paragraph_text):
        colon_pos = paragraph_text.find(':', i)
        if colon_pos == -1:
            break

        raw_label = paragraph_text[label_start:colon_pos]
        # If the label spans a sentence boundary ('. ' or '; ' followed by
        # a capital letter), only the text after the last boundary is the
        # real candidate label. This keeps "Sud Confection. Objet :" from
        # producing label='Sud Confection. Objet'.
        last_boundary = None
        for m in _SENTENCE_BOUNDARY_RE.finditer(raw_label):
            last_boundary = m
        if last_boundary:
            label = raw_label[last_boundary.end():].strip()
        else:
            label = raw_label.strip()

        value = paragraph_text[colon_pos + 1:].strip()

        if len(label) < 1 or len(label) > 200:
            label_start = colon_pos + 1
            i = colon_pos + 1
            continue
        if not re.search(r'[a-zA-ZÀ-ÿ]', label):
            i = colon_pos + 1
            continue
        # Reject time patterns (9:00)
        if colon_pos > 0 and paragraph_text[colon_pos - 1].isdigit():
            if colon_pos + 1 < len(paragraph_text) and paragraph_text[colon_pos + 1].isdigit():
                i = colon_pos + 1
                continue
        if len(label.split()) > 15:
            # Too-long label means this colon's "label" is actually a
            # sentence fragment from an earlier statement. Advance label_start
            # past this colon so the next colon gets a clean candidate label.
            label_start = colon_pos + 1
            i = colon_pos + 1
            continue

        label = re.sub(r'\s*=\s*', ' ', label).strip()
        label = re.sub(r'^[-–—•]\s*', '', label).strip()

        # Check if value starts with a new label:value pair (e.g. "Dénomination : X")
        # This happens when a paragraph has "... SARL : Dénomination : X"
        # In that case, the first colon is a false positive, skip it.
        if ':' in value:
            # Find the position of first colon in value
            first_colon_in_value = value.find(':')
            # If a colon appears within the first ~50 chars, and the text before it
            # looks like a label (few words, mostly letters), it's likely a nested
            # label-value, so skip this colon and retry
            if first_colon_in_value < 50 and first_colon_in_value > 3:
                text_before = value[:first_colon_in_value].strip()
                if len(text_before.split()) <= 5 and re.search(r'[a-zA-ZÀ-ÿ]{3,}', text_before):
                    # Likely a nested label, skip this colon and continue
                    label_start = colon_pos + 1
                    i = colon_pos + 1
                    continue

        return (label, value)

    return None


def _parse_compact_header(lines: list[str]) -> tuple[list[tuple[str, str, int]], int]:
    """
    Parse a compact header block (lines before narrative text).

    Returns:
        (fields, narrative_start_index)
        fields = [(label, value, line_num), ...]
    """
    fields = []
    narrative_start = len(lines)

    # Find where narrative starts
    for i, line in enumerate(lines):
        s = line.strip()
        if not s:
            continue
        if _is_narrative_start(s):
            narrative_start = i
            break

    header_lines = lines[:narrative_start]

    # Track what we've found
    company_parts = []
    address_parts = []
    collecting_address = False
    event_parts = []

    for i, line in enumerate(header_lines):
        s = line.strip()
        if not s:
            if collecting_address:
                collecting_address = False
            continue

        # Skip ALL-CAPS section headers (bulletin section markers like
        # "CONVOCATIONS", "HOMOLOGATION", "SOCIETES ANONYMES", etc.)
        # but keep ALL-CAPS company names (contain a legal-form marker like SA).
        if _is_section_header_line(s):
            continue

        # Check for legal form + capital on same line
        # e.g. "SARL au capital de 500.000 dinars"
        form_cap = re.match(
            r'^(S\.?A\.?R\.?L\.?|SARL|S\.?A\.?\b|SA\b|SUARL|'
            r'Soci[eé]t[eé]\s+anonyme|Soci[eé]t[eé]\s+[àa]\s+responsabilit[eé])\s+'
            r'au\s+capital\s+(?:de\s+)?([\d][\d.\s,]*\s*(?:dinars?|d\.?t?\.?|d))\b',
            s, re.IGNORECASE
        )
        if form_cap:
            fields.append(("Forme juridique", form_cap.group(1).strip(), i))
            fields.append(("Capital social", form_cap.group(2).strip(), i))
            collecting_address = False
            continue

        # Check for "SARL - NAME" or "NAME - SARL" pattern (legal form + name on one line)
        form_name = re.match(
            r'^(S\.?A\.?R\.?L\.?|SARL|SUARL|SA)\s*[-–—]\s*(.+)$',
            s, re.IGNORECASE
        )
        if form_name:
            form = form_name.group(1).strip()
            name = form_name.group(2).strip()
            if len(name) > 1 and len(name) < 100:
                fields.append(("Forme juridique", form, i))
                # Push name into company_parts so multi-line names stitch correctly
                company_parts.append(name)
                collecting_address = False
                continue
        form_name2 = re.match(
            r'^(.+?)\s*[-–—]\s*(S\.?A\.?R\.?L\.?|SARL|SUARL|SA)\s*$',
            s, re.IGNORECASE
        )
        if form_name2:
            name_frag = form_name2.group(1).strip()
            form = form_name2.group(2).strip()
            if len(name_frag) > 1 and len(name_frag) < 100:
                fields.append(("Forme juridique", form, i))
                # Always push into company_parts; final aggregation handles multi-line.
                company_parts.append(name_frag)
                collecting_address = False
                continue

        # Check for standalone legal form line
        form_m = re.match(
            r'^(Soci[eé]t[eé]\s+anonyme|Soci[eé]t[eé]\s+[àa]\s+responsabilit[eé]\s+limit[eé]e|'
            r'S\.?A\.?R\.?L\.?\s*$|SARL\s*$|SA\s*$|SUARL\s*$)',
            s, re.IGNORECASE
        )
        if form_m and len(s) < 50:
            fields.append(("Forme juridique", form_m.group(1).strip(), i))
            collecting_address = False
            continue

        # Check for capital line: "au capital de X dinars" or "Capital : X"
        cap_m = CAPITAL_LINE_RE.search(s)
        if cap_m and not any(f[0] == "Capital social" for f in fields):
            # Only if the capital isn't already found
            cap_text = cap_m.group(1).strip() + " " + cap_m.group(2).strip()
            fields.append(("Capital social", cap_text, i))
            collecting_address = False
            continue
        # Duplicate capital line → skip (don't leak to company_parts)
        if cap_m:
            collecting_address = False
            continue
        # Word-number capital: "Au capital de deux cent treize mille dinars"
        wcap_m = _WORD_NUMBER_CAPITAL_RE.search(s)
        if wcap_m:
            if not any(f[0] == "Capital social" for f in fields):
                cap_text = wcap_m.group(1).strip() + " " + wcap_m.group(2).strip()
                fields.append(("Capital social", cap_text, i))
            collecting_address = False
            continue
        # Word-number capital prefix WITHOUT trailing dinars on same line
        # (continuation expected on next line: "Au capital de deux cent mille" + "dinars (...)")
        if _WORD_CAPITAL_PREFIX_RE.match(s):
            if not any(f[0] == "Capital social" for f in fields):
                fields.append(("Capital social", s, i))
            collecting_address = False
            continue
        # Continuation of capital (e.g. "dinars (213.000DT)", "(213.000 D)")
        if re.match(r'^\s*(?:dinars?|d\.?t?\.?|\(|\d)', s, re.IGNORECASE):
            # Only treat as continuation if Capital social was just added
            if fields and fields[-1][0] == "Capital social":
                prev_label, prev_val, prev_ln = fields[-1]
                fields[-1] = (prev_label, prev_val + " " + s, prev_ln)
                collecting_address = False
                continue

        # Check for Siège social line (with or without colon)
        siege_m = SIEGE_RE.match(s)
        if siege_m:
            addr_val = siege_m.group(1).strip()
            if addr_val:
                address_parts = [addr_val]
            else:
                address_parts = []
            collecting_address = True
            continue

        # If collecting address, this is a continuation
        if collecting_address:
            # Stop collecting if we hit RC/MF or another known pattern
            if RC_LINE_RE.search(s) or MF_LINE_RE.search(s):
                collecting_address = False
                # Fall through to RC/MF handling below
            else:
                address_parts.append(s)
                continue

        # Check for RC line
        rc_m = RC_LINE_RE.search(s)
        if rc_m:
            fields.append(("Registre de commerce", rc_m.group(1).strip(), i))
            collecting_address = False
            continue

        # Check for MF line
        mf_m = MF_LINE_RE.search(s)
        if mf_m:
            fields.append(("Matricule fiscal", mf_m.group(1).strip(), i))
            collecting_address = False
            continue

        # Check for label:value on this line
        lv = _find_label_value_split(s)
        if lv:
            label, value = lv
            fields.append((label, value, i))
            collecting_address = False
            continue

        # Check for standalone address line (contains Tunisian city + street indicator)
        # e.g. "47, rue Mongi Slim - Sfax" or "5014 Beni Hassen - Monastir"
        if not any(f[0] == "Siège social" for f in fields):
            s_lower = s.lower()
            has_city = any(city in s_lower for city in TUNISIAN_CITIES)
            has_street = bool(re.search(
                r'\b(rue|avenue|av\.?|boulevard|bd\.?|route|rte\.?|place|'
                r'cit[eé]|zone|immeuble|imm\.?|r[eé]sidence|quartier|km)\b',
                s_lower))
            has_num = bool(re.match(r'^\s*\d', s))
            if has_city and (has_street or has_num) and len(s) < 150:
                fields.append(("Siège social", s, i))
                collecting_address = False
                continue

        # Otherwise: could be company name or event description
        # Company name is usually a line with mixed case, not too long
        if not any(f[0] == "Denomination" for f in fields):
            company_parts.append(s)

    # Flush address
    if address_parts:
        fields.append(("Siège social", " ".join(address_parts), 0))

    # Process company name parts
    if company_parts:
        # The company name is typically the lines AFTER event description
        # Event descriptions: "Augmentation du capital", "Nomination d'un gérant", etc.
        # Company name: "Société Dar Essaydali", "Jomaâ et Cie", etc.
        #
        # Heuristic: if there are multiple parts, check if first part looks like an event
        # Events usually start with: Augmentation, Nomination, Cession, Modification,
        # Convocation, Transfert, Changement, Dissolution, etc.
        event_words = {
            'augmentation', 'nomination', 'cession', 'modification', 'convocation',
            'transfert', 'changement', 'dissolution', 'liquidation', 'additif',
            'rectificatif', 'errata', 'radiation', 'prorogation', 'fusion',
            'transformation', 'constitution', 'conversion', 'avis', 'notice',
            'mise', 'reduction', 'extrait', 'proces', 'continuation',
            'absorption', 'scission', 'reprise', 'cloture', 'ouverture',
            'demission', 'revocation', 'approbation', 'annonce', 'assemblee',
            'renouvellement', 'agrement', 'homologation', 'designation',
            'ratification', 'agreement', 'ouverture', 'reconstitution',
            'rectification', 'suite', 'changements',
            'reconduction', 'extension', 'retrait', 'adoption', 'annulation',
            'prolongation', 'maintien', 'cooptation', 'revision', 'creation',
            'suppression', 'insertion', 'mention', 'publication', 'depot',
            'erratum', 'erreur', 'rectification', 'correction', 'precision',
        }

        # Continuation words: if a line starts with one of these lowercase words,
        # it's likely a continuation of the previous event description, not a company name.
        # e.g. "Nomination d'un commissaire aux" + "comptes" → both are event text.
        event_continuation_words = {
            'aux', 'du', 'de', 'des', 'et', 'en', 'a', 'au', 'par', 'pour',
            'comptes', 'capital', 'social', 'general', 'gerant', 'directeur',
            'siege', 'statuts', 'associes', 'mandat', 'gerance',
            'commissaire', 'relative',
            'administrateurs', 'administrateur', 'dirigeants', 'dirigeant',
            'actionnaires', 'liquidateur', 'liquidateurs', 'president',
            'objet', 'forme', 'duree', 'denomination', 'raison',
            'limitee', 'limites', 'anonyme', 'unipersonnelle',
        }

        # Trailing connectors: if a line ends with these, the next line is a continuation
        _TRAILING_CONNECTORS = re.compile(
            r'\b(?:de|du|des|la|le|les|et|en|[aà]|au|aux|pour|sur|dans|'
            r"par|avec|chez|vers|entre|depuis|jusqu[e']|d[e']|l[e']|"
            r'ainsi|aussi|puis|ou)\s*[,;]?\s*$',
            re.IGNORECASE
        )

        name_parts = []
        event_text = []
        address_leftovers = []
        in_event = False
        prev_ends_with_connector = False

        for part in company_parts:
            # Filter out address-like lines that leaked past Siège social detection
            if _looks_like_address_fragment(part):
                address_leftovers.append(part)
                continue

            words = part.split()
            first_word = _strip_accents_lower(words[0]) if words else ""
            first_word_clean = re.sub(r'[^a-z]', '', first_word)

            # Match event word by startswith (so "proces-verbal" → "proces")
            is_event_word = first_word_clean in event_words or any(
                first_word_clean.startswith(ew) for ew in event_words if len(ew) >= 5
            )

            # Strong "this is a name" signals — these override event detection
            # on continuation/follow-up lines, but NOT when the line itself
            # starts with an event word (e.g. "Constitution d'une SARL").
            starts_with_societe = bool(re.match(r'^Soci[eé]t[eé]\b', part))
            # Short line (≤ 4 words) with legal form marker → name like "SYBEL — SARL"
            has_legal_form = bool(LEGAL_FORM_MARKER_RE.search(part))
            short_legal_form_line = has_legal_form and len(part.split()) <= 4
            is_name_line = starts_with_societe or short_legal_form_line

            if is_event_word and not starts_with_societe:
                in_event = True
                event_text.append(part)
            elif in_event and first_word_clean in event_continuation_words and not is_name_line:
                event_text.append(part)
            elif in_event and prev_ends_with_connector and not is_name_line:
                event_text.append(part)
            elif in_event and not part[0:1].isupper() and len(part.split()) <= 3 and not is_name_line:
                event_text.append(part)
            else:
                # Company name line
                in_event = False
                name_parts.append(part)

            prev_ends_with_connector = bool(_TRAILING_CONNECTORS.search(part))

        # If we collected address leftovers and Siège social is missing, save them
        if address_leftovers and not any(f[0] == "Siège social" for f in fields):
            fields.append(("Siège social", " ".join(address_leftovers), 0))

        # Check if company name is embedded in the combined text via "de la société X"
        # e.g. "Convocation ... de la société Briqueterie Moderne de Grombalia"
        # Strict uppercase start on the capture — if next char is lowercase ("de
        # Comptabilité..."), keep "Société" as part of the full name instead.
        combined_text = " ".join(event_text + name_parts).strip()
        embedded_name = None
        soc_m = re.search(
            r'(?:[Dd]e\s+la\s+|[Ll]a\s+)[Ss]oci[eé]t[eé]\s+'
            r'[«"\']?([A-ZÀ-Ÿ][^«»"\']*?)\s*[»"\']?\s*$',
            combined_text
        )
        if soc_m:
            embedded_name = _clean_company_name("Société " + soc_m.group(1).strip().rstrip('.,;'))
            idx = combined_text.lower().rfind("de la soci")
            if idx < 0:
                idx = combined_text.lower().rfind("la soci")
            if idx >= 0:
                event_text = [combined_text[:idx].strip()]
                name_parts = []

        if embedded_name:
            fields.append(("Denomination", embedded_name, 0))
        elif name_parts:
            company_name = " ".join(name_parts)
            # Clean: remove leading/trailing "de la société" etc.
            company_name = re.sub(r'\s+de\s+la\s+soci[eé]t[eé]\s*$', '', company_name,
                                  flags=re.IGNORECASE).strip()
            company_name = re.sub(r'^de\s+la\s+soci[eé]t[eé]\s+', '', company_name,
                                  flags=re.IGNORECASE).strip()
            company_name = _clean_company_name(company_name)
            # Drop generic one-word names like bare "Société"
            if company_name and not re.fullmatch(
                r'(?:Soci[eé]t[eé]|SA|SARL|SUARL|Anonyme)',
                company_name, re.IGNORECASE
            ):
                fields.append(("Denomination", company_name, 0))

        if event_text:
            event_joined = " ".join(t for t in event_text if t).strip()
            if event_joined:
                fields.append(("_event_description", event_joined, 0))

    return fields, narrative_start


def _line_by_line_scan(lines: list[str]) -> list[tuple[str, str, int]]:
    """
    Fallback: scan lines individually for Label : Value patterns.
    Used when the document has few or no blank lines.
    """
    fields = []
    i = 0
    current_label = None
    current_value_parts = []
    current_line_num = 0

    def flush():
        nonlocal current_label, current_value_parts, current_line_num
        if current_label:
            value = " ".join(current_value_parts).strip()
            value = re.sub(r'\.\s*$', '', value).strip()
            fields.append((current_label, value, current_line_num))
            current_label = None
            current_value_parts = []

    while i < len(lines):
        s = lines[i].strip()

        if not s:
            i += 1
            continue

        # Try label:value on this line
        lv = _find_label_value_split(s)
        if lv:
            label, value = lv
            # Only accept if label is reasonable (≤8 words)
            if len(label.split()) <= 8:
                flush()
                current_label = label
                current_value_parts = [value] if value else []
                current_line_num = i
                i += 1
                continue

        # Continuation of current field
        if current_label:
            current_value_parts.append(s)

        i += 1

    flush()
    return fields


def parse_document(lines: list[str]) -> dict:
    """
    Parse a JORT document into structured components.

    Returns:
        {
            "header": str or None,
            "preamble": str or None,
            "fields": [(label, value, line_num), ...],
            "reference": str or None,
            "raw_lines": [str, ...],
        }
    """
    n = len(lines)
    if n == 0:
        return {"header": None, "preamble": None, "fields": [],
                "reference": None, "raw_lines": []}

    # ── Extract reference (last non-empty line) ─────────────────────────────
    reference = None
    content_end = n
    for i in range(n - 1, -1, -1):
        if lines[i].strip():
            reference = lines[i].strip()
            content_end = i
            break

    content_lines = lines[:content_end]

    # ── Split into paragraphs ────────────────────────────────────────────────
    paragraphs = _split_paragraphs(content_lines)
    if not paragraphs:
        return {"header": None, "preamble": None, "fields": [],
                "reference": reference, "raw_lines": lines}

    # ── Extract ALL-CAPS header from leading paragraphs ──────────────────────
    header_parts = []
    para_start = 0
    for idx, (para_lines, line_num) in enumerate(paragraphs):
        joined = " ".join(para_lines)
        if is_allcaps_header(joined):
            header_parts.append(joined)
            para_start = idx + 1
        else:
            break
    header = " / ".join(header_parts) if header_parts else None

    # ── Count blank lines to decide parsing strategy ─────────────────────────
    blank_count = sum(1 for l in content_lines if not l.strip())
    colon_lines = sum(1 for l in content_lines
                      if ':' in l and len(l.split(':')[0].strip()) < 80)

    # ── Strategy A: Very few blanks + many colons → line-by-line scan ────────
    if blank_count <= 2 and colon_lines >= 3 and len(paragraphs) <= 3:
        # Skip header paragraphs
        start_line = 0
        if para_start > 0 and paragraphs:
            last_header_para = paragraphs[para_start - 1]
            start_line = last_header_para[1] + len(last_header_para[0])

        scan_lines = content_lines[start_line:]
        fields = _line_by_line_scan(scan_lines)
        # Adjust line numbers
        fields = [(l, v, ln + start_line) for l, v, ln in fields]

        # Try compact header extraction first for fields before colons
        compact_fields, narr_offset = _parse_compact_header(content_lines[start_line:])
        # Merge: compact header fields first, then line-scan fields
        # Avoid duplicates
        existing_labels = {f[0].lower() for f in fields}
        for cf in compact_fields:
            if cf[0].lower() not in existing_labels and not cf[0].startswith("_"):
                fields.insert(0, cf)

        # Collect narrative text after the compact header's narrative_start
        preamble_parts = []
        narr_abs = start_line + narr_offset
        for line in content_lines[narr_abs:]:
            s = line.strip()
            if s:
                preamble_parts.append(s)
        preamble = " ".join(preamble_parts) if preamble_parts else None

        return {"header": header, "preamble": preamble, "fields": fields,
                "reference": reference, "raw_lines": lines}

    # ── Strategy B: Normal document — compact header + paragraph parsing ─────
    all_fields = []
    preamble_parts = []

    # Detect "structured label-value document": if multiple early paragraphs
    # are label-value pairs that aren't compact-header patterns, the document
    # uses structured fields throughout. Compact header's line-by-line scan
    # would truncate multi-line values — skip it and let Strategy B's
    # paragraph-level loop handle everything.
    structured_lv_count = 0
    scan_end = min(para_start + 8, len(paragraphs))
    for idx in range(para_start, scan_end):
        para_lines = paragraphs[idx][0]
        joined_para = " ".join(para_lines)
        if (_find_label_value_split(joined_para) and
                not _looks_like_compact_header_para(para_lines)):
            structured_lv_count += 1
    is_structured_lv_document = structured_lv_count >= 3

    # Step 1: Compact header extraction.
    # Walk paragraphs from para_start, accumulating "header-like" paragraphs
    # until we hit one whose first line is a narrative start, OR a long
    # paragraph that's clearly narrative prose.
    consumed_until = 0
    if not is_structured_lv_document and para_start < len(paragraphs):
        raw_start = paragraphs[para_start][1]
        # Find header_end_line: the start of the first narrative paragraph.
        header_end_line = content_end
        for idx in range(para_start, len(paragraphs)):
            para_lines, line_num = paragraphs[idx]
            first_line = para_lines[0] if para_lines else ""
            # Stop if narrative starts here
            if _is_narrative_start(first_line):
                header_end_line = line_num
                break
            # Long non-header paragraph → narrative
            joined_para = " ".join(para_lines)
            word_count = len(joined_para.split())
            if (word_count > 20 and
                not _looks_like_compact_header_para(para_lines) and
                not _find_label_value_split(joined_para)):
                header_end_line = line_num
                break
            # Multi-line label-value paragraph that isn't a compact header
            # pattern — compact header can't handle multi-line continuation,
            # so stop and let Strategy B's paragraph loop process it.
            if (len(para_lines) > 1 and
                not _looks_like_compact_header_para(para_lines) and
                _find_label_value_split(joined_para)):
                header_end_line = line_num
                break

        raw_end = header_end_line if header_end_line > raw_start else content_end

        compact_fields, narrative_offset = _parse_compact_header(
            content_lines[raw_start:raw_end]
        )

        meaningful_count = sum(1 for l, v, _ in compact_fields if not l.startswith("_"))

        if meaningful_count >= 1:
            for label, value, ln in compact_fields:
                if not label.startswith("_"):
                    all_fields.append((label, value, ln + raw_start))

            narrative_abs = raw_start + narrative_offset

            # If the narrative is INSIDE the same paragraph as the compact header
            # (i.e. the current paragraph has no blank-line boundary with narrative),
            # manually extract narrative lines into preamble_parts.
            current_para_end = content_end
            if para_start + 1 < len(paragraphs):
                current_para_end = paragraphs[para_start + 1][1]

            if narrative_abs < current_para_end:
                for line in content_lines[narrative_abs:current_para_end]:
                    s = line.strip()
                    if s:
                        preamble_parts.append(s)

            # Advance para_start past any paragraphs fully consumed by compact header
            while para_start < len(paragraphs) and paragraphs[para_start][1] < narrative_abs:
                para_start += 1
            # If the current paragraph's narrative has been consumed, skip it too
            if (para_start < len(paragraphs) and
                    paragraphs[para_start][1] < current_para_end and
                    narrative_abs < current_para_end):
                para_start += 1

    # Step 2: Process remaining paragraphs normally
    for para_lines, line_num in paragraphs[para_start:]:
        joined = " ".join(para_lines)

        if is_allcaps_header(joined) and len(joined) > 5:
            continue

        lv = _find_label_value_split(joined)
        if lv:
            label, value = lv
            value = re.sub(r'\.\s*$', '', value).strip()
            all_fields.append((label, value, line_num))
        else:
            preamble_parts.append(joined)

    preamble = " ".join(preamble_parts).strip() if preamble_parts else None

    return {
        "header": header,
        "preamble": preamble,
        "fields": all_fields,
        "reference": reference,
        "raw_lines": lines,
    }
