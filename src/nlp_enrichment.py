"""spaCy-driven enrichment for notice-level event modeling and entities."""

from __future__ import annotations

import re
import unicodedata
from typing import Dict, List, Optional, Tuple


ENTITY_NOISE_PATTERNS = [
    r"\b(?:mf|m\.f|ssp|s\.s\.p|quittance|enregistrement|greffe|tribunal)\b",
    r"\b(?:capital|objet|siege|si[eè]ge|dur[eé]e|statut|statuts|constitution)\b",
    r"\b(?:societe|soci[eé]t[eé]|sarl|suarl|sa|ago|age|pv|p\.v)\b",
    r"\b(?:article|actionnaire|administration|assemblee|assembl[eé]e)\b",
    r"\b(?:d\d{5,}|m\d{4,}|20\d{2})\b",
]

PEOPLE_NOISE_WORDS = {
    "monsieur",
    "madame",
    "mademoiselle",
    "mr",
    "mme",
    "mlle",
    "gerant",
    "gerante",
    "president",
    "directeur",
    "general",
    "statuts",
    "dinars",
    "declare",
    "approuve",
}

PLACE_NOISE_WORDS = {
    "siege",
    "duree",
    "objet",
    "capital",
    "forme",
    "matricule",
    "quittance",
    "greffe",
    "tribunal",
}

PERSON_CONNECTORS = {"ben", "ibn", "el", "al", "de", "du", "des", "la", "le", "d"}
PERSON_HARD_BLOCK = {
    "annonces",
    "mardi",
    "mercredi",
    "jeudi",
    "vendredi",
    "samedi",
    "dimanche",
    "lundi",
    "menuiserie",
    "plomberie",
    "peinture",
    "capital",
    "objet",
    "vente",
    "materiel",
    "materiels",
    "produit",
    "produits",
    "services",
    "travaux",
    "articles",
    "consulting",
    "technology",
    "distribution",
}
ORG_GENERIC_BLOCK = {
    "conseil",
    "assemblee",
    "assemblée",
    "statuts",
    "avis",
    "divers",
    "societes",
    "sociétés",
    "capital",
    "objet",
}
ORG_HARD_BLOCK = {
    "convocation",
    "convocations",
    "avis",
    "divers",
    "reglementaires",
    "réglementaires",
    "syndicats",
    "syndics",
    "associations",
}
PLACE_CUES = {
    "rue",
    "avenue",
    "av",
    "route",
    "cite",
    "cité",
    "immeuble",
    "residence",
    "résidence",
    "zone",
    "boulevard",
    "lot",
    "app",
    "appt",
    "km",
}
KNOWN_TN_CITIES = {
    "tunis",
    "ariana",
    "kairouan",
    "sousse",
    "sfax",
    "gabes",
    "gafsa",
    "mahdia",
    "monastir",
    "nabeul",
    "bizerte",
    "tozeur",
    "ben arous",
    "manouba",
    "zaghouan",
    "medenine",
    "médenine",
    "djerba",
    "carthage",
    "la marsa",
}


EVENT_RULES: Dict[str, List[str]] = {
    "constitution": [
        r"\bconstitution\b",
        r"\bconstituee?\b",
        r"\bcreation\b",
        r"\bil a ete constitue\b",
    ],
    "modification": [
        r"\bmodification\b",
        r"\bchangement\b",
        r"\bmise a jour\b",
        r"\bdiverses resolutions\b",
    ],
    "liquidation": [
        r"\bliquidation\b",
        r"\bliquidateur\b",
        r"\bcessation definitive\b",
    ],
    "dissolution": [
        r"\bdissolution\b",
        r"\bdissoute\b",
        r"\bcessation d'activite\b",
    ],
    "vente": [
        r"\bvente\b",
        r"\bencheres\b",
        r"\badjudication\b",
        r"\bfonds de commerce\b",
    ],
    "cession": [
        r"\bcession\b",
        r"\bparts sociales\b",
        r"\bcessionnaire\b",
    ],
    "nomination": [
        r"\bnomination\b",
        r"\bnomme\b",
        r"\bdesigne\b",
        r"\bg[eé]rant\b",
    ],
    "fusion": [r"\bfusion\b", r"\babsorption\b", r"\bscission\b"],
    "transformation": [r"\btransformation\b", r"\bchangement de forme\b"],
    "convocation": [r"\bconvocation\b", r"\bassemblee generale\b", r"\bordre du jour\b"],
    "rectificatif": [r"\brectificatif\b", r"\berrata\b", r"\bcorrection\b"],
}

EVENT_LEMMA_HINTS: Dict[str, set[str]] = {
    "constitution": {"constitution", "constituer", "creation"},
    "modification": {"modification", "modifier", "changement", "mise"},
    "liquidation": {"liquidation", "liquidateur"},
    "dissolution": {"dissolution", "dissoudre", "cessation"},
    "vente": {"vente", "encheres", "adjudication"},
    "cession": {"cession", "ceder", "part"},
    "nomination": {"nomination", "nommer", "designer", "gerant"},
    "fusion": {"fusion", "absorber", "scission"},
    "transformation": {"transformation", "forme"},
    "convocation": {"convocation", "assemblee", "ordre"},
    "rectificatif": {"rectificatif", "errata", "correction"},
}

_NLP = None
_NLP_MODEL_NAME = None
_NLP_FAILED = False


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFD", text)
    text = "".join(ch for ch in text if unicodedata.category(ch) != "Mn")
    return re.sub(r"\s+", " ", text.lower()).strip()


def _load_spacy(model_name: str = "fr_core_news_sm"):
    global _NLP, _NLP_MODEL_NAME, _NLP_FAILED
    if _NLP is not None and _NLP_MODEL_NAME == model_name:
        return _NLP
    if _NLP_FAILED:
        return None

    try:
        import spacy

        _NLP = spacy.load(model_name, disable=["textcat"])
        _NLP_MODEL_NAME = model_name
        return _NLP
    except Exception:
        _NLP_FAILED = True
        return None


def _rule_scores(text_norm: str, events_schema: Optional[dict]) -> Dict[str, float]:
    scores = {event: 0.0 for event in EVENT_RULES}
    for event, patterns in EVENT_RULES.items():
        for pattern in patterns:
            if re.search(pattern, text_norm, flags=re.IGNORECASE):
                scores[event] += 1.0

    if events_schema:
        for event_name, event_data in events_schema.items():
            for keyword in event_data.get("keywords", []):
                if _normalize(str(keyword)) in text_norm:
                    key = _normalize(str(event_name))
                    if key in scores:
                        scores[key] += 0.7
                    break
    return scores


def _lemma_scores(doc) -> Dict[str, float]:
    lemmas = {_normalize(token.lemma_ or token.text) for token in doc if token.is_alpha}
    scores = {event: 0.0 for event in EVENT_LEMMA_HINTS}
    for event, hints in EVENT_LEMMA_HINTS.items():
        overlap = lemmas.intersection(hints)
        if overlap:
            scores[event] += min(1.5, 0.5 * len(overlap))
    return scores


def _extract_entities(doc) -> Dict[str, List[str]]:
    doc_norm = _normalize(doc.text)
    title_people_matches = re.findall(
        r"\b(?:mr|mme|mlle|melle|monsieur|madame|mademoiselle)\.?\s+([A-Z][A-Za-zÀ-ÖØ-öø-ÿ'\-]+(?:\s+[A-Z][A-Za-zÀ-ÖØ-öø-ÿ'\-]+){0,3})",
        doc.text,
        flags=re.IGNORECASE,
    )
    title_people_keys = {_normalize(m) for m in title_people_matches if m.strip()}

    def _normalize_key(value: str) -> str:
        return _normalize(value)

    def _strip_titles(value: str) -> str:
        return re.sub(
            r"^(?:mr|mme|mlle|melle|monsieur|madame|mademoiselle)\.?\s+",
            "",
            value,
            flags=re.IGNORECASE,
        ).strip()

    def _is_noise(value: str, kind: str) -> bool:
        if not value:
            return True
        compact = value.strip(" ,.;:-")
        norm = _normalize(compact)
        if len(norm) < 3:
            return True
        if re.search(r"\d{3,}", norm):
            return True
        if re.fullmatch(r"[a-z]\.?", norm):
            return True
        if sum(ch.isalpha() for ch in compact) < 3:
            return True
        if any(re.search(pat, norm) for pat in ENTITY_NOISE_PATTERNS):
            return True

        tokens = [t for t in re.split(r"\s+", norm) if t]
        if kind == "people":
            if re.search(r"\d", norm):
                return True
            if any(tok in PEOPLE_NOISE_WORDS for tok in tokens):
                return True
            if any(tok in PERSON_HARD_BLOCK for tok in tokens):
                return True
            # Keep only name-like spans (TitleCase tokens and optional connectors)
            clean_tokens = [t for t in re.split(r"[\s\-']+", value) if t]
            if not clean_tokens:
                return True
            alpha_tokens = [t for t in clean_tokens if any(ch.isalpha() for ch in t)]
            if len(alpha_tokens) < 2:
                return True
            for tok in alpha_tokens:
                low = _normalize(tok)
                if low in PERSON_CONNECTORS:
                    continue
                if not tok[0].isupper():
                    return True
            if any(
                re.search(rf"\b{cue}\s+{re.escape(norm)}\b", doc_norm)
                for cue in ("rue", "avenue", "route", "cite", "cité")
            ):
                return True
            # Precision-first: keep person entities if they look like titled names in text.
            if title_people_keys and norm not in title_people_keys:
                if not any(norm in k or k in norm for k in title_people_keys):
                    return True
        elif kind == "places":
            if any(tok in PLACE_NOISE_WORDS for tok in tokens):
                return True
            has_city = any(city in norm for city in KNOWN_TN_CITIES)
            has_place_cue = any(cue in tokens for cue in PLACE_CUES)
            has_address_digit = bool(re.search(r"\d", norm))
            if not (has_city or has_place_cue or has_address_digit):
                return True
        else:
            if len(tokens) == 1 and tokens[0] in {"sarl", "suarl", "sa", "societe", "société"}:
                return True
            if len(tokens) <= 2 and all(tok in ORG_GENERIC_BLOCK for tok in tokens):
                return True
            if any(tok in ORG_HARD_BLOCK for tok in tokens):
                return True
            has_org_cue = any(
                cue in norm
                for cue in [
                    "societe",
                    "société",
                    "sarl",
                    "suarl",
                    "sa",
                    "company",
                    "consulting",
                    "services",
                    "industrie",
                    "holding",
                    "distribution",
                    "trading",
                ]
            )
            is_acronym = bool(re.fullmatch(r"[A-Z0-9&\-\.]{2,10}", value))
            if not (has_org_cue or is_acronym):
                return True
        return False

    people: List[str] = []
    orgs: List[str] = []
    places: List[str] = []
    seen = set()
    for ent in doc.ents:
        value = re.sub(r"\s+", " ", ent.text).strip(" ,.;:-")
        if ent.label_ == "PER":
            value = _strip_titles(value)
        if not value:
            continue
        if ent.label_ == "PER":
            kind = "people"
        elif ent.label_ == "ORG":
            kind = "organizations"
        elif ent.label_ in {"LOC", "GPE"}:
            kind = "places"
        else:
            continue

        if _is_noise(value, kind):
            continue

        key = (kind, _normalize_key(value))
        if key in seen:
            continue
        seen.add(key)
        if kind == "people":
            people.append(value)
        elif kind == "organizations":
            orgs.append(value)
        elif kind == "places":
            places.append(value)
    return {
        "people": people[:15],
        "organizations": orgs[:15],
        "places": places[:15],
    }


def _detect_subtype(text_norm: str, primary_event: str) -> Optional[str]:
    if primary_event == "modification":
        if re.search(r"\baugmentation\s+de\s+capital\b", text_norm):
            return "capital_increase"
        if re.search(r"\b(reduction|diminution)\s+de\s+capital\b", text_norm):
            return "capital_decrease"
        if re.search(r"\btransfert\s+de\s+siege\b", text_norm):
            return "transfer_head_office"
        if re.search(r"\bchangement\s+de\s+gerant\b|\bnomination\b", text_norm):
            return "management_change"
        if re.search(r"\bcession\s+de\s+parts\b", text_norm):
            return "cession_parts"
    if primary_event == "vente":
        if "fonds de commerce" in text_norm:
            return "commerce_fund"
        if "encheres" in text_norm or "adjudication" in text_norm:
            return "auction"
    return None


def enrich_notice(
    text: str,
    doc_type: str,
    events_schema: Optional[dict] = None,
    enable_nlp: bool = True,
    model_name: str = "fr_core_news_sm",
) -> Dict[str, object]:
    """Return event modeling and optional spaCy entity enrichment for one notice."""
    text_norm = _normalize(text)
    scores = _rule_scores(text_norm, events_schema)

    # Structural prior from parser classification.
    if doc_type.startswith("constitution"):
        scores["constitution"] += 2.0
    elif doc_type == "modification":
        scores["modification"] += 2.0
    elif doc_type == "dissolution":
        scores["dissolution"] += 2.0
    elif doc_type == "auction":
        scores["vente"] += 2.0

    entities = {"people": [], "organizations": [], "places": []}
    nlp_enabled = False
    nlp_model = None
    if enable_nlp:
        nlp = _load_spacy(model_name=model_name)
        if nlp is not None:
            nlp_enabled = True
            nlp_model = model_name
            doc = nlp(text[:12000])
            lemma_boost = _lemma_scores(doc)
            for event, value in lemma_boost.items():
                scores[event] = scores.get(event, 0.0) + value
            entities = _extract_entities(doc)

    ordered = sorted(scores.items(), key=lambda item: item[1], reverse=True)
    primary_event, top_score = ordered[0] if ordered else ("other", 0.0)
    secondary_events = [name for name, score in ordered[1:4] if score > 0]

    if top_score <= 0 and doc_type:
        primary_event = doc_type

    subtype = _detect_subtype(text_norm, primary_event)
    confidence = round(min(0.99, 0.35 + (top_score * 0.12)), 2) if top_score > 0 else 0.2

    return {
        "primary_event": primary_event,
        "event_subtype": subtype,
        "secondary_events": secondary_events,
        "confidence": confidence,
        "nlp_enabled": nlp_enabled,
        "nlp_model": nlp_model,
        "entities": entities,
    }
