"""
Flat fields → nested JSON per document type.

Takes cleaned fields + document type and produces the final nested structure.
"""

from .narrative import decompose_narrative, extract_company_name_from_narrative
from .cleaners import extract_address_enhanced


def _pick(fields: dict, *keys) -> dict:
    """Pick keys from fields dict, removing them. Returns found items."""
    result = {}
    for k in keys:
        if k in fields:
            result[k] = fields.pop(k)
    return result


def _get(fields: dict, key, default=None):
    """Get and remove a key from fields."""
    return fields.pop(key, default)


def structure_constitution_sa(fields: dict, meta: dict) -> dict:
    """Structure for SA constitution documents."""
    f = dict(fields)  # work on copy

    company_name = _get(f, "denomination")
    if not company_name:
        preamble = meta.get("preamble", "") or ""
        company_name = extract_company_name_from_narrative(preamble)

    doc = {
        "document_metadata": {
            "file_name": meta.get("file_name"),
            "document_id": meta.get("document_id"),
            "document_type": meta.get("header") or "Constitution d'une Societe Anonyme",
            "action": _get(f, "categorie_publication"),
            "public_offering": False,
        },
        "company_info": {
            "company_name": company_name,
            "commercial_name": _get(f, "nom_commercial"),
            "legal_form": _get(f, "forme_juridique", "Societe Anonyme"),
            "nationality": _get(f, "nationalite"),
            "headquarters": extract_address_enhanced(_get(f, "siege_social") or ""),
            "corporate_purpose": _get(f, "objet_social"),
            "duration_years": _get(f, "duree"),
        },
        "capital_structure": {
            "total_share_capital": _get(f, "capital_social"),
            "paid_up_capital": _get(f, "capital_libere"),
            "subscribed_amount": _get(f, "montant_souscrit"),
            "shares": _get(f, "nombre_actions"),
            "nominal_value": _get(f, "valeur_nominale"),
            "contributions_in_kind": _get(f, "apports"),
            "special_advantages": _get(f, "avantages_particuliers"),
        },
        "registration_details": {
            "filing_info": _get(f, "date_lieu_depot_statuts"),
            "deposit": _get(f, "depot"),
            "tax_id": _get(f, "matricule_fiscal"),
            "commercial_register": _get(f, "registre_commerce"),
            "unique_id": _get(f, "identifiant_unique"),
        },
        "governance_and_finance": {
            "general_assembly_admission": _get(f, "conditions_admission_vote"),
            "profit_distribution": _get(f, "repartition_resultats"),
            "liquidation_bonus": _get(f, "boni_liquidation"),
            "convocation_method": _get(f, "modalites_convocation"),
            "general_assembly": _get(f, "assemblee_generale_constitutive"),
            "fiscal_year": _get(f, "exercice_social"),
        },
        "subscription_details": {
            "receiving_institution": _get(f, "etablissement_financier_souscription"),
            "subscription_info": _get(f, "declaration_souscription_versement"),
        },
        "management": {
            "founders": _get(f, "fondateurs"),
            "board_of_directors": _get(f, "conseil_administration"),
            "administrators": _get(f, "administrateurs"),
            "president": _get(f, "president"),
            "ceo": _get(f, "president_directeur_general"),
            "general_director": _get(f, "directeur_general"),
            "auditors": _get(f, "commissaires_aux_comptes"),
        },
    }

    # Check public offering from header/preamble
    preamble = meta.get("preamble", "") or ""
    if "faisant appel public" in preamble.lower() and "ne faisant" not in preamble.lower():
        doc["document_metadata"]["public_offering"] = True

    # Clean up None values in nested dicts
    doc = _clean_nones(doc)

    # Remaining fields go to extra_fields
    extra = _pop_internal(f)
    f.update(extra)
    if f:
        doc["extra_fields"] = f

    return doc


def structure_constitution_sarl(fields: dict, meta: dict) -> dict:
    """Structure for SARL/SUARL constitution documents."""
    f = dict(fields)

    company_name = _get(f, "denomination")
    if not company_name:
        preamble = meta.get("preamble", "") or ""
        company_name = extract_company_name_from_narrative(preamble)

    doc = {
        "document_metadata": {
            "file_name": meta.get("file_name"),
            "document_id": meta.get("document_id"),
            "document_type": meta.get("header") or "Constitution d'une SARL",
            "action": _get(f, "categorie_publication"),
        },
        "company_info": {
            "company_name": company_name,
            "commercial_name": _get(f, "nom_commercial"),
            "legal_form": _get(f, "forme_juridique", "SARL"),
            "nationality": _get(f, "nationalite"),
            "headquarters": extract_address_enhanced(_get(f, "siege_social") or ""),
            "corporate_purpose": _get(f, "objet_social"),
            "duration_years": _get(f, "duree"),
        },
        "capital_structure": {
            "total_share_capital": _get(f, "capital_social"),
            "paid_up_capital": _get(f, "capital_libere"),
            "shares": _get(f, "nombre_actions"),
            "nominal_value": _get(f, "valeur_nominale"),
            "contributions_in_kind": _get(f, "apports"),
            "special_advantages": _get(f, "avantages_particuliers"),
        },
        "management": {
            "managers": _get(f, "gerants"),
            "administrators": _get(f, "administrateurs"),
            "auditors": _get(f, "commissaires_aux_comptes"),
        },
        "registration_details": {
            "filing_info": _get(f, "date_lieu_depot_statuts"),
            "deposit": _get(f, "depot"),
            "tax_id": _get(f, "matricule_fiscal"),
            "commercial_register": _get(f, "registre_commerce"),
            "unique_id": _get(f, "identifiant_unique"),
        },
    }

    doc = _clean_nones(doc)

    extra = _pop_internal(f)
    f.update(extra)
    if f:
        doc["extra_fields"] = f

    return doc


def structure_modification(fields: dict, meta: dict) -> dict:
    """Structure for modification documents (version >= 2)."""
    f = dict(fields)

    company_name = _get(f, "denomination")

    doc = {
        "document_metadata": {
            "file_name": meta.get("file_name"),
            "document_id": meta.get("document_id"),
            "document_type": meta.get("header") or "Modification",
            "events": meta.get("events", []),
        },
        "company_info": {
            "company_name": company_name,
            "legal_form": _get(f, "forme_juridique"),
            "headquarters": extract_address_enhanced(_get(f, "siege_social") or ""),
            "capital": _get(f, "capital_social"),
            "commercial_register": _get(f, "registre_commerce"),
            "tax_id": _get(f, "matricule_fiscal"),
        },
    }

    # Decompose narrative into structured data
    preamble = meta.get("preamble")
    if preamble:
        decomposed = decompose_narrative(preamble)
        if decomposed:
            doc.update(decomposed)

        # Fallback: pull company name out of narrative if compact header missed it
        if not company_name:
            fallback_name = extract_company_name_from_narrative(preamble)
            if fallback_name:
                company_name = fallback_name
                doc["company_info"]["company_name"] = fallback_name

    doc = _clean_nones(doc)

    extra = _pop_internal(f)
    f.update(extra)
    if f:
        doc["extra_fields"] = f

    return doc


def structure_auction(fields: dict, meta: dict) -> dict:
    """Structure for VEPA (auction) documents."""
    f = dict(fields)

    # Auction fields come as extra_fields with normalized underscore keys
    # because they aren't in data.json's field list.
    # Merge extra dict into f for easier access.
    extra = f.pop("_extra", {})
    f.update(extra)

    doc = {
        "document_metadata": {
            "file_name": meta.get("file_name"),
            "document_id": meta.get("document_id"),
            "document_type": meta.get("header") or "Vente aux Encheres Publiques",
        },
    }

    # Map auction-specific fields (try multiple key variants)
    def _pick_any(d, *keys):
        for k in keys:
            if k in d:
                return d.pop(k)
        return None

    pursuer = _pick_any(f, "la_poursuivante", "poursuivante")
    pursued = _pick_any(f, "la_partie_poursuivie", "partie_poursuivie")
    lawyer = _pick_any(f, "l'avocat_poursuivant", "avocat_poursuivant")
    property_info = _pick_any(f, "l'immeuble_objet_de_la_vente", "immeuble_objet_de_la_vente")
    price = _pick_any(f, "la_mise_a_prix", "mise_a_prix")
    date_lieu = _pick_any(f, "date_et_lieu_de_l'audience", "date_et_lieu_de_la_vente")
    observation = _pick_any(f, "observation", "observations")

    if pursuer:
        doc["pursuer"] = pursuer
    if pursued:
        doc["pursued"] = pursued
    if lawyer:
        doc["pursuing_lawyer"] = lawyer
    if property_info:
        doc["property"] = property_info
    if price:
        doc["starting_price"] = price
    if date_lieu:
        doc["auction_date_location"] = date_lieu
    if observation:
        doc["observations"] = observation

    # Decompose narrative context into structured data
    preamble = meta.get("preamble")
    if preamble:
        decomposed = decompose_narrative(preamble)
        if decomposed:
            doc.update(decomposed)

    doc = _clean_nones(doc)

    extra = _pop_internal(f)
    f.update(extra)
    if f:
        doc["extra_fields"] = f

    return doc


def structure_commerce_fund(fields: dict, meta: dict) -> dict:
    """Structure for FCCC (commerce fund) documents."""
    f = dict(fields)

    doc = {
        "document_metadata": {
            "file_name": meta.get("file_name"),
            "document_id": meta.get("document_id"),
            "document_type": meta.get("header") or "Fonds de Commerce",
        },
    }

    preamble = meta.get("preamble")
    if preamble:
        decomposed = decompose_narrative(preamble)
        if decomposed:
            doc.update(decomposed)

    doc = _clean_nones(doc)

    extra = _pop_internal(f)
    f.update(extra)
    if f:
        doc["details"] = f

    return doc


def structure_cooperative(fields: dict, meta: dict) -> dict:
    """Structure for COPB (cooperative) documents."""
    f = dict(fields)

    doc = {
        "document_metadata": {
            "file_name": meta.get("file_name"),
            "document_id": meta.get("document_id"),
            "document_type": meta.get("header") or "Cooperative",
        },
        "cooperative_info": {
            "name": _get(f, "denomination"),
            "headquarters": _get(f, "siege_social"),
            "purpose": _get(f, "objet_social"),
            "duration_years": _get(f, "duree"),
            "capital": _get(f, "capital_social"),
        },
        "management": {
            "general_assembly": _get(f, "assemblee_generale_constitutive"),
            "administrators": _get(f, "administrateurs"),
            "president": _get(f, "president"),
        },
        "registration_details": {
            "deposit": _get(f, "depot"),
        },
    }

    preamble = meta.get("preamble")
    if preamble:
        decomposed = decompose_narrative(preamble)
        if decomposed:
            doc.update(decomposed)

    doc = _clean_nones(doc)

    extra = _pop_internal(f)
    f.update(extra)
    if f:
        doc["extra_fields"] = f

    return doc


def structure_general(fields: dict, meta: dict) -> dict:
    """Generic structure for unrecognized document types."""
    f = dict(fields)

    doc = {
        "document_metadata": {
            "file_name": meta.get("file_name"),
            "document_id": meta.get("document_id"),
            "document_type": meta.get("header") or meta.get("doc_type", "general"),
            "events": meta.get("events", []),
        },
    }

    preamble = meta.get("preamble")
    if preamble:
        decomposed = decompose_narrative(preamble)
        if decomposed:
            doc.update(decomposed)

    extra = _pop_internal(f)
    f.update(extra)
    if f:
        doc["fields"] = f

    doc = _clean_nones(doc)

    return doc


def _pop_internal(fields: dict) -> dict:
    """Remove internal metadata keys. Returns _extra dict if present."""
    extra = fields.pop("_extra", {})
    for key in list(fields.keys()):
        if key.startswith("_"):
            del fields[key]
    return extra


def _clean_nones(d):
    """Recursively remove None values and empty dicts from nested structure."""
    if isinstance(d, dict):
        cleaned = {}
        for k, v in d.items():
            cv = _clean_nones(v)
            if cv is not None and cv != {} and cv != []:
                cleaned[k] = cv
        return cleaned
    if isinstance(d, list):
        return [_clean_nones(x) for x in d if _clean_nones(x) is not None]
    return d


# ── Dispatcher ───────────────────────────────────────────────────────────────

STRUCTURERS = {
    "constitution_sa": structure_constitution_sa,
    "constitution_sarl": structure_constitution_sarl,
    "constitution_suarl": structure_constitution_sarl,  # same structure
    "modification": structure_modification,
    "auction": structure_auction,
    "commerce_fund": structure_commerce_fund,
    "cooperative": structure_cooperative,
    "association": structure_general,
    "dissolution": structure_modification,  # similar to modification
    "general": structure_general,
}


def structure_output(cleaned_fields: dict, doc_type: str, meta: dict) -> dict:
    """Route to the appropriate structurer based on document type."""
    structurer = STRUCTURERS.get(doc_type, structure_general)
    return structurer(cleaned_fields, meta)
