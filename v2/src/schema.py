"""
Unified schema builder for v2 output.

Converts v1 structured records into v2 unified schema with:
- Company info (normalized across all types)
- Changes (before/after for modifications)
- Entities (people, addresses, amounts, dates)
- Procedural info
- Extraction metadata (confidence, quality scores)
"""

from typing import Any, Dict, List, Optional


def build_v2_record(v1_record: Dict[str, Any]) -> Dict[str, Any]:
    """
    Convert a v1 record to v2 unified schema.

    Args:
        v1_record: Record from v1 output_all.json

    Returns:
        v2 schema dict with: document, company, changes, entities, procedural, extraction
    """
    meta = v1_record.get("document_metadata", {})
    doc_type = meta.get("document_type", "")

    # Extract core fields from v1 structure
    company_info = v1_record.get("company_info", {})
    capital_structure = v1_record.get("capital_structure", {})

    # Build v2 structure
    v2_record = {
        "document": {
            "id": meta.get("document_id", ""),
            "type": _normalize_doc_type(doc_type),
            "filing_date": meta.get("filing_date"),
            "source": "jort",
            "version": 2.0,
            "raw_type_label": doc_type
        },
        "company": {
            "name": company_info.get("company_name"),
            "aliases": [],
            "legal_form": company_info.get("legal_form"),
            "status": "active",  # TODO: infer from document type
            "capital": _extract_capital(capital_structure),
            "headquarters": _extract_address(company_info.get("headquarters")),
            "management": _extract_management(v1_record),
            "registration": {
                "commercial_register": company_info.get("commercial_register"),
                "tax_id": company_info.get("tax_id"),
                "filing_info": company_info.get("filing_info")
            }
        },
        "changes": _extract_changes(v1_record, doc_type),
        "entities": {
            "people": v1_record.get("people", []),
            "addresses": _extract_all_addresses(v1_record),
            "amounts": v1_record.get("amounts", []),
            "dates": v1_record.get("dates", [])
        },
        "procedural": _extract_procedural(v1_record),
        "extraction": {
            "quality_score": _calculate_quality_score(v1_record),
            "fields_found": _count_extracted_fields(v1_record),
            "fields_missing": _list_missing_fields(v1_record, doc_type),
            "warnings": _identify_warnings(v1_record),
            "schema_version": "v2.0"
        }
    }

    return v2_record


def _normalize_doc_type(raw_type: str) -> str:
    """Map v1 document type labels to v2 type codes."""
    type_map = {
        "Constitution d'une Societe Anonyme": "constitution_sa",
        "Constitution d'une SARL": "constitution_sarl",
        "Modification": "modification",
        "Vente aux Encheres Publiques": "auction",
        "Fonds de Commerce": "commerce_fund",
        "Cooperative": "cooperative",
        "VENTES AUX ENCHERES PUBLIQUES": "auction",
        "FONDS DE COMMERCE VENTES DE FONDS DE COMMERCE": "commerce_fund",
    }
    return type_map.get(raw_type, "general")


def _extract_capital(capital_structure: Dict) -> Optional[Dict]:
    """Extract capital from v1 capital_structure."""
    if not capital_structure:
        return None

    capital = capital_structure.get("total_share_capital")
    if isinstance(capital, dict):
        return {
            "amount": capital.get("amount"),
            "currency": capital.get("currency", "TND"),
            "confirmed": True,
            "source": "structured"
        }
    return None


def _extract_address(raw_address: Any) -> Optional[Dict]:
    """Extract normalized address from v1 headquarters."""
    if not raw_address:
        return None

    if isinstance(raw_address, dict):
        return {
            "raw": raw_address.get("raw", ""),
            "street": raw_address.get("address", ""),
            "city": raw_address.get("city", ""),
            "postal_code": raw_address.get("postal_code"),
            "country": raw_address.get("country", "Tunisia"),
            "confidence": 0.85
        }

    # If it's a string, return as-is
    return {
        "raw": str(raw_address),
        "confidence": 0.5
    }


def _extract_management(v1_record: Dict) -> Dict:
    """Extract management info from company_info and management sections."""
    company_info = v1_record.get("company_info", {})
    management = v1_record.get("management", {})

    return {
        "founders": management.get("founders", []),
        "managers": management.get("managers", []),
        "administrators": management.get("administrators", []),
        "board_of_directors": management.get("board_of_directors", []),
        "president": management.get("president"),
        "ceo": management.get("ceo"),
        "auditors": management.get("auditors", [])
    }


def _extract_changes(v1_record: Dict, doc_type: str) -> List[Dict]:
    """Extract before/after changes from modification documents."""
    if "modification" not in doc_type.lower():
        return []

    changes = []

    # Extract capital changes from decisions
    decisions = v1_record.get("decisions", [])
    for decision in decisions:
        if decision.get("type") == "capital_increase":
            changes.append({
                "type": "capital_increase",
                "before": decision.get("from", {}).get("value"),
                "after": decision.get("to", {}).get("value"),
                "method": decision.get("method", "decision"),
                "confirmed": True,
                "source": "procedural"
            })
        elif decision.get("type") == "bylaw_modification":
            changes.append({
                "type": "bylaw_modification",
                "articles": decision.get("articles", []),
                "confirmed": True,
                "source": "procedural"
            })

    return changes


def _extract_all_addresses(v1_record: Dict) -> List[Dict]:
    """Extract all addresses from various v1 sections."""
    addresses = []

    company_info = v1_record.get("company_info", {})
    if company_info.get("headquarters"):
        addr = _extract_address(company_info.get("headquarters"))
        if addr:
            addr["type"] = "headquarters"
            addresses.append(addr)

    # TODO: Extract from entities if available
    entities = v1_record.get("entities", {})
    if entities:
        for addr in entities.get("addresses", []):
            if addr not in addresses:
                addresses.append(addr)

    return addresses


def _extract_procedural(v1_record: Dict) -> Dict:
    """Extract procedural info from v1 procedural section."""
    procedural = v1_record.get("procedural", {})

    return {
        "enregistrement": procedural.get("enregistrement"),
        "depot": procedural.get("depot"),
        "jugement": procedural.get("jugement"),
        "pv_date": procedural.get("pv_date"),
        "meeting_type": procedural.get("meeting_type")
    }


def _calculate_quality_score(v1_record: Dict) -> float:
    """Calculate overall extraction quality score (0.0 - 1.0)."""
    company_info = v1_record.get("company_info", {})

    # Has company name: +0.4
    score = 0.4 if company_info.get("company_name") else 0.0

    # Has capital: +0.2
    score += 0.2 if v1_record.get("capital_structure", {}).get("total_share_capital") else 0.0

    # Has address: +0.2
    score += 0.2 if company_info.get("headquarters") else 0.0

    # Has management/procedural: +0.2
    score += 0.1 if v1_record.get("management") else 0.0
    score += 0.1 if v1_record.get("procedural") else 0.0

    return min(score, 1.0)


def _count_extracted_fields(v1_record: Dict) -> int:
    """Count number of non-empty fields extracted."""
    count = 0
    for section in ["company_info", "capital_structure", "management",
                    "registration_details", "governance_and_finance", "procedural"]:
        section_data = v1_record.get(section)
        if section_data:
            count += sum(1 for v in section_data.values() if v)
    return count


def _list_missing_fields(v1_record: Dict, doc_type: str) -> List[str]:
    """List fields expected but not found."""
    expected_fields = {
        "constitution_sa": [
            "company_name", "legal_form", "headquarters", "capital_social",
            "objet_social", "duree", "management"
        ],
        "constitution_sarl": [
            "company_name", "legal_form", "headquarters", "capital_social",
            "objet_social", "duree", "managers"
        ],
        "modification": [
            "company_name", "legal_form", "capital_social"
        ]
    }

    doc_type_norm = _normalize_doc_type(doc_type)
    expected = expected_fields.get(doc_type_norm, [])

    missing = []
    for field in expected:
        # Simple check — in practice, inspect nested structures
        if not v1_record.get("company_info", {}).get(field):
            missing.append(field)

    return missing


def _identify_warnings(v1_record: Dict) -> List[str]:
    """Identify data quality warnings."""
    warnings = []

    company_info = v1_record.get("company_info", {})

    # Check for incomplete address
    address = company_info.get("headquarters")
    if address and isinstance(address, dict):
        if not address.get("city"):
            warnings.append("address_missing_city")
        if len(str(address.get("raw", ""))) < 5:
            warnings.append("address_possibly_incomplete")

    # Check for text amounts (should be numeric)
    capital = v1_record.get("capital_structure", {}).get("total_share_capital")
    if isinstance(capital, str) and capital:
        warnings.append("amount_as_text")

    # Check for missing names in constitution/modification
    doc_type = v1_record.get("document_metadata", {}).get("document_type", "")
    if ("Constitution" in doc_type or "Modification" in doc_type):
        if not company_info.get("company_name"):
            warnings.append("missing_company_name_critical")

    return warnings


def convert_v1_to_v2(v1_output_path: str, v2_output_path: str) -> None:
    """
    Batch convert v1 output JSON to v2 schema.

    Args:
        v1_output_path: Path to v1 output_all.json
        v2_output_path: Where to write v2 output
    """
    import json

    # Load v1 output
    with open(v1_output_path, encoding='utf-8') as f:
        v1_data = json.load(f)

    # Convert records
    v2_records = []
    for v1_record in v1_data.get('records', []):
        try:
            v2_record = build_v2_record(v1_record)
            v2_records.append(v2_record)
        except Exception as e:
            print(f"Error converting {v1_record.get('document_metadata', {}).get('file_name')}: {e}")
            # Fall back to v1 record
            v2_records.append(v1_record)

    # Write v2 output
    v2_output = {
        "schema_version": "2.0",
        "parser": "jort-parser-v2",
        "total": len(v2_records),
        "records": v2_records
    }

    with open(v2_output_path, 'w', encoding='utf-8') as f:
        json.dump(v2_output, f, ensure_ascii=False, indent=2)

    print(f"Converted {len(v2_records)} records to v2 schema")
    print(f"Output: {v2_output_path}")


if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1:
        convert_v1_to_v2(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else "output_v2.json")
