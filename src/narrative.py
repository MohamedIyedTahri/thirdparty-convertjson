"""
Narrative text decomposer.

Takes prose legal text and extracts EVERY piece of information as structured
data: dates, amounts, people, places, reference numbers, decisions,
bylaw modifications, appointments, etc.

The goal is maximum granularity — nothing left as raw text.

Returns a dict with sub-components:
    {
        "procedural": {
            "pv": {"date": "2003-12-15", "meeting_type": "..."},
            "enregistrement": {"location": "...", "date": "...",
                               "quittance": "...", "number": "...",
                               "registre": "...", "folio": "...", "case": "..."},
            "depot": {"tribunal": "...", "date": "...", "number": "..."},
            "jugement": {"number": "...", "date": "...", "court": "..."},
        },
        "decisions": [
            {"type": "capital_increase", "from": 2163000, "to": 2263000, ...},
            {"type": "appointment", "role": "gérante", "person": "..."},
            {"type": "bylaw_modification", "articles": [7]},
            ...
        ],
        "agenda": ["item 1", "item 2", ...],
        "people": [{"name": "...", "role": "...", "details": "..."}],
        "amounts": [{"value": 150000, "currency": "TND", "context": "..."}],
        "dates": [{"iso": "2003-12-15", "context": "..."}],
    }
"""

import re
import unicodedata

from .cleaners import FRENCH_MONTHS, TUNISIAN_CITIES, clean_amount, clean_date


# ── Normalization helper ─────────────────────────────────────────────────────

def _strip_accents(text: str) -> str:
    nfkd = unicodedata.normalize("NFKD", text)
    return "".join(c for c in nfkd if not unicodedata.combining(c))


# ── Date extraction ──────────────────────────────────────────────────────────

FRENCH_DATE_RE = re.compile(
    r'(\d{1,2})\s+(janvier|f[eé]vrier|mars|avril|mai|juin|juillet|ao[uû]t|'
    r'septembre|octobre|novembre|d[eé]cembre)\s+(\d{4})',
    re.IGNORECASE
)

NUMERIC_DATE_RE = re.compile(r'(\d{1,2})[/\-](\d{1,2})[/\-](\d{4})')


def _parse_french_date(day: int, month_str: str, year: int) -> str | None:
    """Convert French month name to ISO date."""
    month_key = _strip_accents(month_str.lower())
    month = FRENCH_MONTHS.get(month_key)
    if month and 1 <= day <= 31:
        return f"{year:04d}-{month:02d}-{day:02d}"
    return None


def find_all_dates(text: str) -> list[dict]:
    """Find all unique dates in text, in order of appearance."""
    dates = []
    seen = set()

    for m in FRENCH_DATE_RE.finditer(text):
        iso = _parse_french_date(int(m.group(1)), m.group(2), int(m.group(3)))
        if iso and iso not in seen:
            seen.add(iso)
            dates.append({"iso": iso, "pos": m.start()})

    for m in NUMERIC_DATE_RE.finditer(text):
        d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if 1 <= mo <= 12 and 1 <= d <= 31:
            iso = f"{y:04d}-{mo:02d}-{d:02d}"
            if iso not in seen:
                seen.add(iso)
                dates.append({"iso": iso, "pos": m.start()})

    dates.sort(key=lambda d: d["pos"])
    return dates


# ── Amount extraction (context-aware) ─────────────────────────────────────────

# Match "N dinars" and also "cent mille (100.000) dinars"
AMOUNT_NUM_RE = re.compile(
    r'(\d{1,3}(?:[.\s]\d{3})*(?:,\d+)?)\s*'
    r'(?:dinars?|d\.?t\.?|DT|TND)\b',
    re.IGNORECASE
)
# Match "(N.NNN)" parenthesized numeric forms
PAREN_NUM_RE = re.compile(r'\((\d{1,3}(?:[.\s]\d{3})*)\)')


def _parse_number_str(num_str: str) -> int | None:
    """Parse '2.263.000' → 2263000 or '153.155,000' → 153155."""
    if ',' in num_str:
        int_part, _ = num_str.rsplit(',', 1)
    else:
        int_part = num_str
    int_part = int_part.replace('.', '').replace(' ', '')
    try:
        return int(int_part)
    except ValueError:
        return None


# ── French number words → integer ────────────────────────────────────────────

FRENCH_NUM_WORDS = {
    'zero': 0, 'un': 1, 'une': 1, 'deux': 2, 'trois': 3, 'quatre': 4,
    'cinq': 5, 'six': 6, 'sept': 7, 'huit': 8, 'neuf': 9, 'dix': 10,
    'onze': 11, 'douze': 12, 'treize': 13, 'quatorze': 14, 'quinze': 15,
    'seize': 16, 'vingt': 20, 'trente': 30, 'quarante': 40, 'cinquante': 50,
    'soixante': 60,
    'cent': 100, 'cents': 100,
    'mille': 1000, 'milles': 1000,
    'million': 1000000, 'millions': 1000000,
    'milliard': 1000000000, 'milliards': 1000000000,
}


def _parse_french_words_number(text: str) -> int | None:
    """
    Parse French word numbers like 'trois mille', 'cent cinquante mille',
    'six cent soixante mille', 'deux millions cinq cent mille'.
    Returns None if no recognizable number words found.
    """
    text = _strip_accents(text.lower())
    # Remove "et" and "-"
    text = re.sub(r"[\-']", " ", text)
    words = re.findall(r"\b[a-z]+\b", text)
    if not words:
        return None

    total = 0
    current = 0
    found_any = False

    for w in words:
        if w == 'et':
            continue
        if w not in FRENCH_NUM_WORDS:
            # Stop at non-number word (unless it's "et" between number words)
            break
        found_any = True
        val = FRENCH_NUM_WORDS[w]
        if val == 100:
            current = max(1, current) * 100
        elif val == 1000:
            total += max(1, current) * 1000
            current = 0
        elif val >= 1000000:
            total += max(1, current) * val
            current = 0
        else:
            current += val

    total += current
    return total if found_any and total > 0 else None


def find_all_amounts(text: str) -> list[dict]:
    """Find all unique monetary amounts, in order of appearance."""
    amounts = []
    seen = set()
    for m in AMOUNT_NUM_RE.finditer(text):
        val = _parse_number_str(m.group(1))
        if val is None or val in seen:
            continue
        seen.add(val)
        amounts.append({"value": val, "currency": "TND", "pos": m.start()})
    return amounts


# ── Reference number extraction ──────────────────────────────────────────────

QUITTANCE_RE = re.compile(
    r'quittance\s+(?:n[°o]?\s*|num[eé]ro\s+)?([A-Z0-9/]+)',
    re.IGNORECASE
)
ENREGISTREMENT_NUM_RE = re.compile(
    r'enregistrement\s+n[°o]?\s*([A-Z0-9/]+)',
    re.IGNORECASE
)
DEPOT_NUM_RE = re.compile(
    r"(?:sous\s+le\s+(?:n[°o]?|num[eé]ro)\s*|(?:n[°o]?|num[eé]ro)\s+)(D\s*\d+)",
    re.IGNORECASE
)
GENERIC_NUM_RE = re.compile(
    r'(?:sous\s+le\s+)?n[°o]?\s*:?\s*([A-Z]?\d{5,}[A-Z/\d]*)',
    re.IGNORECASE
)
REGISTRE_RE = re.compile(r'registre\s+([A-Z]?\d+)', re.IGNORECASE)
FOLIO_RE = re.compile(r'folio\s+(\d+)', re.IGNORECASE)
CASE_RE = re.compile(r'case\s+(\d+)', re.IGNORECASE)
JUGEMENT_RE = re.compile(r"jugement\s+n[°o]?\s*(\d+)", re.IGNORECASE)
VOLUME_RE = re.compile(r'volume\s+(\d+)', re.IGNORECASE)


# ── Tribunal / Recette extraction ────────────────────────────────────────────

TRIBUNAL_RE = re.compile(
    r"tribunal\s+de\s+(?:premi[eè]re\s+instance|grande\s+instance)"
    r"(?:\s+(?:de|d['\u2019]))?\s+([A-Z][\wÀ-ÿ\s'\u2019\-]{2,40})",
    re.IGNORECASE
)
RECETTE_RE = re.compile(
    r"recette\s+(?:des\s+finances|d['\u2019]enregistrement[^,]*?)"
    r"(?:\s+(?:de|d['\u2019]|[aà]))?\s+"
    r"([A-Z][\wÀ-ÿ\s'\u2019\-]{2,40}?)(?=[,\.\s]|le\b|$)",
    re.IGNORECASE
)
GREFFE_RE = re.compile(
    r"greffe\s+du\s+tribunal\s+de\s+premi[eè]re\s+instance"
    r"(?:\s+(?:de|d['\u2019]))?\s+([A-Z][\wÀ-ÿ\s'\u2019\-]{2,40})",
    re.IGNORECASE
)


def _trim_name(name: str) -> str:
    """Trim trailing words/punctuation from a captured name."""
    name = name.strip().rstrip(',.;:').strip()
    # Stop at strong continuation words that clearly end a name/phrase.
    # NOTE: do NOT include 'aux' (commissaire aux comptes) or 'de' (tribunal de première instance).
    stop_words = [' en date ', ' sous ', ' est ', ' a été ', ' a ete ',
                  ' pour les ', ' selon ', ' dont ', ' le greffe ',
                  ' et dont ', ' dans ', ' qui ']
    lower = name.lower()
    for sw in stop_words:
        idx = lower.find(sw)
        if idx > 0:
            name = name[:idx].strip()
            lower = name.lower()
    # Trim trailing " le <day> <month> <year>" date mention
    name = re.sub(
        r'\s+le\s+\d{1,2}\s+(?:janvier|f[eé]vrier|mars|avril|mai|juin|juillet|'
        r'ao[uû]t|septembre|octobre|novembre|d[eé]cembre)\s+\d{4}.*$',
        '', name, flags=re.IGNORECASE
    )
    # Trim trailing " en date..."
    name = re.sub(r'\s+en\s+date\s+.*$', '', name, flags=re.IGNORECASE)
    return name.strip().rstrip(',.;:').strip()


# ── Procedural (PV/enregistrement/dépôt) extraction ──────────────────────────

MEETING_TYPE_RE = re.compile(
    r"(?:assembl[eé]e\s+g[eé]n[eé]rale\s+"
    r"(?:extraordinaire|ordinaire|constitutive|mixte)|"
    r"conseil\s+d['\u2019]administration|"
    r"r[eé]union\s+du\s+conseil|"
    r"AGE|AGO|AGOA|AGC)",
    re.IGNORECASE
)


def extract_procedural(text: str) -> dict:
    """Extract PV / enregistrement / dépôt / jugement info from narrative."""
    result = {}

    # Meeting type
    mt = MEETING_TYPE_RE.search(text)
    if mt:
        result["meeting_type"] = mt.group(0).strip()

    # PV: first date near "PV" / "procès-verbal" / "délibérations"
    pv_match = re.search(
        r"(?:PV|proc[eè]s[\-\s]verbal|d[eé]lib[eé]rations?|"
        r"acte|assembl[eé]e)"
        r"[^.]{0,80}?"
        r"(\d{1,2}\s+(?:janvier|f[eé]vrier|mars|avril|mai|juin|juillet|"
        r"ao[uû]t|septembre|octobre|novembre|d[eé]cembre)\s+\d{4})",
        text, re.IGNORECASE
    )
    if pv_match:
        m = FRENCH_DATE_RE.search(pv_match.group(1))
        if m:
            iso = _parse_french_date(int(m.group(1)), m.group(2), int(m.group(3)))
            if iso:
                result["pv_date"] = iso

    # Enregistrement block
    enreg = {}
    # Location: find Tunisian city near "recette des finances" keyword
    rec_m = re.search(
        r"(?:recette\s+(?:des\s+finances|d['\u2019]enregistrement[^.]{0,60}?))",
        text, re.IGNORECASE
    )
    if rec_m:
        # Scan the next 150 chars for a known Tunisian city
        snippet = text[rec_m.end():rec_m.end() + 150].lower()
        for city in sorted(TUNISIAN_CITIES, key=len, reverse=True):
            if city in snippet:
                enreg["location"] = city.title()
                break

    # Enregistrement date (date that appears after "enregistré")
    enr_date_m = re.search(
        r"enregistr[eé][^.]{0,80}?"
        r"(\d{1,2}\s+(?:janvier|f[eé]vrier|mars|avril|mai|juin|juillet|"
        r"ao[uû]t|septembre|octobre|novembre|d[eé]cembre)\s+\d{4})",
        text, re.IGNORECASE
    )
    if enr_date_m:
        m = FRENCH_DATE_RE.search(enr_date_m.group(1))
        if m:
            iso = _parse_french_date(int(m.group(1)), m.group(2), int(m.group(3)))
            if iso:
                enreg["date"] = iso

    qm = QUITTANCE_RE.search(text)
    if qm:
        enreg["quittance"] = qm.group(1).strip().rstrip(',.')

    enm = ENREGISTREMENT_NUM_RE.search(text)
    if enm:
        enreg["number"] = enm.group(1).strip().rstrip(',.')

    vm = VOLUME_RE.search(text)
    if vm:
        enreg["volume"] = vm.group(1)
    rm = REGISTRE_RE.search(text)
    if rm:
        enreg["registre"] = rm.group(1)
    fm = FOLIO_RE.search(text)
    if fm:
        enreg["folio"] = fm.group(1)
    cm = CASE_RE.search(text)
    if cm:
        enreg["case"] = cm.group(1)

    if enreg:
        result["enregistrement"] = enreg

    # Dépôt block
    depot = {}
    gm = GREFFE_RE.search(text) or TRIBUNAL_RE.search(text)
    if gm:
        depot["tribunal"] = _trim_name(gm.group(1))

    # Dépôt date: date following "déposées" / "déposé"
    dep_date_m = re.search(
        r"(?:d[eé]pos[eé]s?|d[eé]p[oô]t)[^.]{0,120}?"
        r"(\d{1,2}\s+(?:janvier|f[eé]vrier|mars|avril|mai|juin|juillet|"
        r"ao[uû]t|septembre|octobre|novembre|d[eé]cembre)\s+\d{4})",
        text, re.IGNORECASE
    )
    if dep_date_m:
        m = FRENCH_DATE_RE.search(dep_date_m.group(1))
        if m:
            iso = _parse_french_date(int(m.group(1)), m.group(2), int(m.group(3)))
            if iso:
                depot["date"] = iso

    dnm = DEPOT_NUM_RE.search(text)
    if dnm:
        depot["number"] = dnm.group(1).strip().replace(' ', '')

    if depot:
        result["depot"] = depot

    # Jugement
    jm = JUGEMENT_RE.search(text)
    if jm:
        jug = {"number": jm.group(1)}
        # Find nearby date
        jug_snippet = text[jm.start():jm.start() + 200]
        jm_date = FRENCH_DATE_RE.search(jug_snippet)
        if jm_date:
            iso = _parse_french_date(int(jm_date.group(1)), jm_date.group(2),
                                     int(jm_date.group(3)))
            if iso:
                jug["date"] = iso
        # Find nearby tribunal
        jt = TRIBUNAL_RE.search(text)
        if jt:
            jug["court"] = _trim_name(jt.group(1))
        result["jugement"] = jug

    return result


# ── Decision extraction ──────────────────────────────────────────────────────

def _split_into_decision_points(text: str) -> list[str]:
    """
    Break narrative into atomic decision clauses.
    Splits on bullet markers, numbered items, and decision connectives.
    """
    # Replace bullet markers with pipe delimiter
    t = re.sub(r'(?:^|\s)[-•·–—]\s+', '\n|', text)
    # Numbered items "1.", "1)", "1-"
    t = re.sub(r'(?:^|\s)(\d+)\s*[\.\)\-]\s+', '\n|', t)

    # Split on strong decision connectives
    t = re.sub(
        r"(?:il\s+a\s+[eé]t[eé]\s+(?:[eé]galement\s+)?d[eé]cid[eé]|"
        r"il\s+est\s+d[eé]cid[eé]|"
        r"a\s+d[eé]cid[eé]\s+de|ont\s+d[eé]cid[eé]\s*(?:de|:)?|"
        r"associ[eé]s\s+ont\s+d[eé]cid[eé]|"
        r"il\s+appert\s+(?:que|de))\s*(?::|que)?\s*",
        "\n|", t, flags=re.IGNORECASE
    )

    parts = [p.strip() for p in t.split('|') if p.strip()]
    # Filter out very short or empty fragments
    return [p.rstrip('.').strip() for p in parts if len(p) > 5]


def _classify_decision(clause: str) -> str | None:
    """Return decision type based on keywords in clause."""
    cl = _strip_accents(clause.lower())

    if re.search(r'\baugment(?:er|ation)\s+(?:le\s+|du\s+)?capital\b', cl):
        return "capital_increase"
    if re.search(r'\b(?:diminu(?:er|tion)|reduc(?:tion|ire)|reduit)'
                 r'\s+(?:le\s+|du\s+)?capital\b', cl):
        return "capital_decrease"
    if re.search(r'\bramen(?:er|e)\s+(?:le\s+|du\s+)?capital\b', cl):
        return "capital_change"
    if re.search(r'\bcapital\s+(?:a\s+ete|est)\s+(?:augmente|reduit|porte|ramene)',
                 cl):
        return "capital_change"
    if re.search(r"\bcession\s+(?:de\s+|des\s+)?(?:parts|actions)\b", cl):
        return "share_transfer"
    if re.search(r"\bcede\b", cl) and re.search(r"\b(?:parts|actions)\b", cl):
        return "share_transfer"
    if re.search(r'\bnommee?\b|\bnomination\b', cl):
        return "appointment"
    if re.search(r'\brevocation\b|\brevoque\b|\bdemission\b', cl):
        return "dismissal"
    if re.search(r'\bmodifier?\s+(?:en\s+consequence\s+)?l[\'\s]article', cl):
        return "bylaw_modification"
    if re.search(r"\bmodification\s+(?:de\s+)?l['\s]article", cl):
        return "bylaw_modification"
    if re.search(r'\bdissol(?:ution|ver|ution\s+anticipee)\b', cl):
        return "dissolution"
    if re.search(r'\bliquidation\b', cl):
        return "liquidation"
    if re.search(r"\btransfert\s+(?:du\s+)?siege\b|\btransfere\s+le\s+siege\b|"
                 r"\btransferer\s+le\s+siege\b", cl):
        return "headquarters_change"
    if re.search(r"\bchangement\s+de\s+denomination\b", cl):
        return "name_change"
    if re.search(r"\bmise\s+a\s+jour\s+des?\s+statuts\b", cl):
        return "bylaw_update"
    if re.search(r"\bprorogation\s+(?:de\s+)?la\s+duree\b", cl):
        return "duration_extension"
    if re.search(r"\bouverture\s+d['\s]une\s+succursale\b", cl):
        return "branch_opening"
    if re.search(r"\bapprouv(?:e|ation)\b", cl):
        return "approval"
    if re.search(r"\binterdiction\s+de\b", cl):
        return "prohibition"
    if re.search(r"\blecture\s+du\s+rapport\b", cl):
        return "report_reading"
    if re.search(r"\baffectation\s+des\s+resultats\b", cl):
        return "profit_allocation"
    if re.search(r"\bquitus\b", cl):
        return "discharge"
    return None


# ── Per-type decision parsers ────────────────────────────────────────────────

def _parse_capital_decision(clause: str) -> dict:
    """Extract from/to/amount from a capital-change clause."""
    result = {}

    # Pattern: "de X dinars à Y dinars" (digits, with DT/dinars/D suffixes)
    _cur = r'(?:dinars?|DT|D\.?T\.?|D\b)'
    from_to = re.search(
        rf'de\s+(\d[\d.\s]*)\s*{_cur}\s*,?\s+[àa]\s+(\d[\d.\s]*)\s*{_cur}',
        clause, re.IGNORECASE
    )
    if from_to:
        fv = _parse_number_str(from_to.group(1))
        tv = _parse_number_str(from_to.group(2))
        if fv is not None:
            result["from"] = {"value": fv, "currency": "TND"}
        if tv is not None:
            result["to"] = {"value": tv, "currency": "TND"}

    # Pattern: "de trois mille dinars à dix mille dinars" (word numbers)
    if "from" not in result:
        wt = re.search(
            r'de\s+((?:(?:zero|un|une|deux|trois|quatre|cinq|six|sept|huit|neuf|'
            r'dix|onze|douze|treize|quatorze|quinze|seize|vingt|trente|quarante|'
            r'cinquante|soixante|cent|cents|mille|milles|millions?|milliards?|et)\s*)+)'
            r'\s*(?:dinars?|D)\s+[àa]\s+'
            r'((?:(?:zero|un|une|deux|trois|quatre|cinq|six|sept|huit|neuf|'
            r'dix|onze|douze|treize|quatorze|quinze|seize|vingt|trente|quarante|'
            r'cinquante|soixante|cent|cents|mille|milles|millions?|milliards?|et)\s*)+)'
            r'\s*(?:dinars?|D)',
            clause, re.IGNORECASE
        )
        if wt:
            fv = _parse_french_words_number(wt.group(1))
            tv = _parse_french_words_number(wt.group(2))
            if fv is not None:
                result["from"] = {"value": fv, "currency": "TND"}
            if tv is not None:
                result["to"] = {"value": tv, "currency": "TND"}

    # Pattern: "le porter de X à Y" (explicit)
    porter = re.search(
        rf'porter\s+de\s+(\d[\d.\s]*)\s*{_cur}?\s*,?\s+[àa]\s+'
        rf'(\d[\d.\s]*)\s*{_cur}?',
        clause, re.IGNORECASE
    )
    if porter and "from" not in result:
        fv = _parse_number_str(porter.group(1))
        tv = _parse_number_str(porter.group(2))
        if fv is not None:
            result["from"] = {"value": fv, "currency": "TND"}
        if tv is not None:
            result["to"] = {"value": tv, "currency": "TND"}

    # Increase amount: "augmenter ... de X dinars"
    amt = re.search(
        r"augment(?:er|ation)\s+(?:du\s+)?(?:capital\s+)?(?:social\s+)?"
        r"(?:de\s+)?(?:la\s+soci[eé]t[eé]\s+de\s+)?"
        r"(?:\w+\s+){0,5}?"
        r"(\d[\d.\s]*)\s*(?:dinars?|D\b)",
        clause, re.IGNORECASE
    )
    if amt and "increase_amount" not in result:
        v = _parse_number_str(amt.group(1))
        if v is not None:
            result["increase_amount"] = {"value": v, "currency": "TND"}

    # New shares creation: "création de N actions de X dinars chacune"
    shares = re.search(
        r'cr[eé]ation\s+de\s+(?:\w+\s+){0,5}?(\d[\d.\s]*)\s*(?:\(\d[\d.\s]*\)\s*)?'
        r'(actions?|parts?)\s+(?:\w+\s+){0,3}?(?:de\s+(\d[\d.\s]*)\s*(?:dinars?|D))?',
        clause, re.IGNORECASE
    )
    if shares:
        count = _parse_number_str(shares.group(1))
        new_shares = {}
        if count is not None:
            new_shares["count"] = count
        new_shares["type"] = shares.group(2).lower()
        if shares.group(3):
            nv = _parse_number_str(shares.group(3))
            if nv is not None:
                new_shares["nominal_value"] = {"value": nv, "currency": "TND"}
        if new_shares:
            result["new_shares"] = new_shares

    # Method: "en numéraire", "en nature", "par incorporation"
    if re.search(r'en\s+num[eé]raire', clause, re.IGNORECASE):
        result["method"] = "cash"
    elif re.search(r'en\s+nature', clause, re.IGNORECASE):
        result["method"] = "in_kind"
    elif re.search(r'par\s+incorporation', clause, re.IGNORECASE):
        result["method"] = "incorporation"

    if re.search(r'renonciation\s+au\s+droit\s+pr[eé]f[eé]rentiel', clause,
                 re.IGNORECASE):
        result["preferential_right_waived"] = True

    return result


def _parse_bylaw_decision(clause: str) -> dict:
    """Extract article numbers from a bylaw-modification clause."""
    articles = []
    # Match "article N" or "articles N et M" or "articles N, M et P"
    for m in re.finditer(r"l['\s]?articles?\s+([\d,\set]+?)(?:\s+des\s+statuts|\.|\s*$)",
                         clause, re.IGNORECASE):
        nums_str = m.group(1)
        for num_m in re.finditer(r'\d+', nums_str):
            articles.append(int(num_m.group(0)))
    if not articles:
        for m in re.finditer(r'\barticle\s+(\d+)', clause, re.IGNORECASE):
            articles.append(int(m.group(1)))
    return {"articles": sorted(set(articles))} if articles else {}


ROLE_KEYWORD_RE = re.compile(
    r"\b(g[eé]rante?s?|co\-?g[eé]rante?|"
    r"pr[eé]sident(?:\s+directeur\s+g[eé]n[eé]ral)?|"
    r"directeur\s+g[eé]n[eé]ral|directrice\s+g[eé]n[eé]rale|"
    r"commissaire\s+aux\s+comptes|"
    r"commissaire\s+[aà]\s+l['\u2019]ex[eé]cution|"
    r"administrateur(?:\s+unique)?|liquidateur|"
    r"repr[eé]sentant\s+l[eé]gal)\b",
    re.IGNORECASE
)


def _parse_appointment_decision(clause: str) -> dict:
    """Extract person + role from an appointment clause."""
    result = {}

    # Find the person (M./Mme/cabinet/société X)
    person_m = re.search(
        r"((?:M(?:adame|me|onsieur|r|lle)\.?\s+)[A-ZÀ-ÿ][\wÀ-ÿ'\u2019\- ]+|"
        r"(?:le\s+)?cabinet\s+[A-ZÀ-ÿ][\wÀ-ÿ'\u2019\- &]+)",
        clause, re.IGNORECASE
    )
    if person_m:
        result["person"] = _trim_name(person_m.group(1))

    # Find the role via keyword match (captures full phrase incl. "aux comptes")
    role_m = ROLE_KEYWORD_RE.search(clause)
    if role_m:
        result["role"] = role_m.group(1).lower().strip()

    return result


def _parse_share_transfer_decision(clause: str) -> dict:
    """Extract cession details."""
    result = {}

    # Count of shares
    count_m = re.search(
        r"(\d[\d.\s]*)\s*parts?(?:\s+sociales?)?\b|(\d[\d.\s]*)\s*actions?\b",
        clause, re.IGNORECASE
    )
    if count_m:
        raw = count_m.group(1) or count_m.group(2)
        v = _parse_number_str(raw)
        if v is not None:
            result["count"] = v

    # Transferor (X cède)
    transferor_m = re.search(
        r"(M(?:adame|me|onsieur|r)\.?\s+[\wÀ-ÿ'\u2019\- ]+?)\s+c[eè]de",
        clause, re.IGNORECASE
    )
    if transferor_m:
        result["from"] = _trim_name(transferor_m.group(1))

    # Transferee ("à X")
    transferee_m = re.search(
        r"[aà]\s+(M(?:adame|me|onsieur|r)\.?\s+[\wÀ-ÿ'\u2019\- ]+)",
        clause
    )
    if transferee_m:
        result["to"] = _trim_name(transferee_m.group(1))

    # Value per share
    val_m = re.search(
        r"(?:valeur\s+(?:chacune\s+)?de|chacune\s+de)\s+(\d[\d.\s]*)\s*(?:dinars?|D)",
        clause, re.IGNORECASE
    )
    if val_m:
        v = _parse_number_str(val_m.group(1))
        if v is not None:
            result["nominal_value"] = {"value": v, "currency": "TND"}

    return result


def extract_decisions(text: str) -> list[dict]:
    """
    Split narrative into atomic decisions and parse each one.
    """
    clauses = _split_into_decision_points(text)
    decisions = []

    for clause in clauses:
        dtype = _classify_decision(clause)
        if not dtype:
            continue

        decision = {"type": dtype}

        if dtype in ("capital_increase", "capital_decrease", "capital_change"):
            details = _parse_capital_decision(clause)
            decision.update(details)
        elif dtype == "bylaw_modification":
            details = _parse_bylaw_decision(clause)
            decision.update(details)
        elif dtype == "appointment":
            details = _parse_appointment_decision(clause)
            decision.update(details)
        elif dtype == "share_transfer":
            details = _parse_share_transfer_decision(clause)
            decision.update(details)

        decisions.append(decision)

    return decisions


# ── Agenda (order of the day) extraction ─────────────────────────────────────

def extract_agenda(text: str) -> list[str]:
    """
    Extract agenda items from "ordre du jour suivant : - item1 - item2".
    """
    # Find "ordre du jour" section
    odj = re.search(
        r"ordre\s+du\s+jour\s+suivant\s*:?\s*(.+?)(?:$|Le\s+(?:g[eé]rant|pr[eé]sident))",
        text, re.IGNORECASE | re.DOTALL
    )
    if not odj:
        return []
    section = odj.group(1)

    # Split on bullet markers
    items = []
    # Remove leading "- " and split
    parts = re.split(r'\s*[-•·–—]\s+', section)
    for p in parts:
        p = p.strip().rstrip('.').strip()
        if len(p) > 5 and len(p) < 500:
            items.append(p)
    return items


# ── People extraction (names + nationalities) ────────────────────────────────

PERSON_RE = re.compile(
    r"(M(?:adame|me|onsieur|r|lle)\.?\s+[A-ZÀ-ÿ][\wÀ-ÿ'\u2019\- ]+?)"
    r"(?=[,\.]|\s+(?:est|a\s+[eé]t[eé]|c[eè]de|agissant|demeurant|domicili|"
    r"tunisien|fran[çc]ais|de\s+nationalit|nomm|cabinet|et\s+|pour|n[eé]\b))",
    re.IGNORECASE
)


def extract_people(text: str) -> list[dict]:
    """Extract all named people with any context."""
    people = []
    seen = set()
    for m in PERSON_RE.finditer(text):
        name = _trim_name(m.group(1))
        if name and name.lower() not in seen and len(name) > 4:
            seen.add(name.lower())
            people.append({"name": name, "pos": m.start()})
    return people


# ── Main entry point ─────────────────────────────────────────────────────────

# ── Company name extraction from narrative ──────────────────────────────────

COMPANY_IN_NARRATIVE_RE = re.compile(
    r'(?:de\s+la|dans\s+la|la|des\s+associ[eé]s?\s+de\s+la)\s+'
    r'(soci[eé]t[eé]\s+'
    r'[«"\']?'
    r'[A-ZÀ-Ÿ][\w\sÀ-ÿ\'\-\."&]{2,80}?)'
    r'[»"\']?'
    r'(?=\s+(?:d[\'\u2019]une|au\s+capital|[àa]\s+responsabilit|'
    r'sarl|sa\b|suarl|dont|dans\s+le|ayant|sise|sis\b|au\s+si[eè]ge|'
    r'immatricul|\.|,|$))',
    re.IGNORECASE
)

# Inline "dénommée X" pattern found in narrative-style constitutions:
# "il a été constitué une SARL dénommée Sté Tunisienne de Marbre Thala 'Sotumat',"
# or "il a été constitué une société dénommée : Sud Confection."
# Captures the name up to a boundary (comma, semicolon, period, or field label).
DENOMMEE_RE = re.compile(
    r'd[eé]nomm[eé]e?\s*:?\s*'
    r'([A-ZÀ-ŸÉ][^,;:]{2,140}?)'
    r'(?=\s*(?:[,;:]|\.\s+[A-ZÀ-Ÿ]|$|\s+(?:dur[eé]e|si[eè]ge|capital|objet|dont|pour|'
    r'au\s+capital|ayant|sise|sis\b|immatricul|g[eé]rance|g[eé]rant)))',
    re.IGNORECASE
)


_QUOTE_STRIP_CHARS = '«»"\'\u201C\u201D\u2018\u2019`.,;:()[]'


def _normalize_narrative_name(name: str) -> str | None:
    """Clean + validate a name extracted from narrative prose."""
    name = name.strip().strip(_QUOTE_STRIP_CHARS).strip()
    # Normalize "Société" prefix casing (keep first letter uppercase)
    name = re.sub(r'^soci[eé]t[eé]\b',
                  lambda m: 'Société' if 'é' in m.group(0).lower() else 'Societe',
                  name, flags=re.IGNORECASE)
    # Drop if it's just a legal-form word or bare "Société"
    if re.match(r'^(soci[eé]t[eé]|anonyme|[àa]\s+responsabilit|unipersonnelle|sarl|sa|suarl)$',
                name, re.IGNORECASE):
        return None
    if len(name) < 3:
        return None
    if not any(c.isupper() for c in name):
        return None
    return name


def extract_company_name_from_narrative(text: str) -> str | None:
    """Find a company name buried in narrative prose.

    Looks for patterns like 'la société X', 'de la société "X"', or
    'constitué une SARL dénommée X'.
    Returns the first well-formed name, or None.
    """
    if not text:
        return None

    # Try "dénommée X" first — more specific, higher confidence.
    m = DENOMMEE_RE.search(text)
    if m:
        name = _normalize_narrative_name(m.group(1))
        if name:
            return name

    matches = COMPANY_IN_NARRATIVE_RE.findall(text)
    for raw in matches:
        name = _normalize_narrative_name(raw)
        if name:
            return name
    return None


def decompose_narrative(text: str) -> dict:
    """
    Decompose narrative prose into maximum-granularity structured data.

    Returns dict with procedural/decisions/agenda/people/amounts/dates.
    Returns empty dict if text is None or empty.
    """
    if not text or not text.strip():
        return {}

    result = {}

    procedural = extract_procedural(text)
    if procedural:
        result["procedural"] = procedural

    decisions = extract_decisions(text)
    if decisions:
        result["decisions"] = decisions

    agenda = extract_agenda(text)
    if agenda:
        result["agenda"] = agenda

    people = extract_people(text)
    if people:
        # Strip positions from final output
        result["people"] = [{"name": p["name"]} for p in people]

    amounts = find_all_amounts(text)
    if amounts:
        result["amounts"] = [{"value": a["value"], "currency": a["currency"]}
                             for a in amounts]

    dates = find_all_dates(text)
    if dates:
        result["dates"] = [{"iso": d["iso"]} for d in dates]

    return result
