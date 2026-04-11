# JORT Parser v2 Specification

**Target:** Address v1 limitations, add context-aware extraction, improve from 93.8% to 99%+

**Phase Duration:** 3 phases, ~2-3 weeks implementation

---

## Phase 1: Bug Fixes & Incremental Improvements (Week 1)

### 1.1 Cleaner Fixes
- [ ] Fix address double-nesting: `{"raw": {"raw": "X"}}` → `{"raw": "X", "city": "", "address": ""}`
- [ ] Enhance `clean_amount()` for bare suffixes: `"19.000D"` → `{amount: 19000, currency: "TND"}`
- [ ] Add word-number parsing: `"Trente mille dinars"` → `{amount: 30000, currency: "TND"}`
- [ ] Validate all cleaners handle None/empty inputs gracefully

### 1.2 Classifier Enhancements
- [ ] Add missing label variants to `data.json`:
  - objet_social: "Objet", "Activité", "Acte", "Exploitation"
  - conditions_admission: "Droit de vote", "Conditions d'admission"
  - repartition_resultats: "Distribution", "Affectation des résultats"
- [ ] Fix DENOMMEE_RE for lowercase after colon: `"dénommée : sud"` → `"sud"`
- [ ] Add field cleaners for currently-unmapped fields (5 fields landing in extra_fields consistently)

### 1.3 Document Type Routing
- [ ] Add "addendum" document type for files like `2003A0574SURLB2.txt`
- [ ] Route version 2+ with "Additif" in header to addendum, not modification
- [ ] Create minimal addendum structurer (metadata only, no company extraction)

### Expected Outcome
- [ ] SARL constitutions: 89/93 → 92/93 (+3)
- [ ] Modifications: 265/285 → 275/285 (+10)
- [ ] Overall: 361/385 (93.8%) → 379/397 (95.6%)

---

## Phase 2: Context-Aware Structuring (Week 2)

### 2.1 Modification Enhancement
- [ ] Extract before/after change tracking from narrative
  - Pattern: `"passage du capital de X à Y"` → `{type: "capital_increase", from: X, to: Y}`
  - Pattern: `"nomination d'un gérant"` → `{type: "manager_change", new_manager: X}`
  - Pattern: `"changement du siège social"` → `{type: "address_change", new_address: X}`
- [ ] Create `structure_modification_enhanced` with:
  ```json
  {
    "company_info": {...},
    "changes": [
      {"type": "capital_increase", "from": 100000, "to": 200000, "confirmed": true},
      {"type": "address_change", "old_address": "X", "new_address": "Y", "confirmed": false}
    ],
    "procedural": {...},
    "people": [...]
  }
  ```
- [ ] Add change confidence scoring: `confirmed: true` if procedural confirms

### 2.2 Enhanced Narrative Decomposition
- [ ] Improve `decompose_narrative()` to extract:
  - Management changes (specific person replacements)
  - Activity changes (from X to Y)
  - Governance changes (voting rights, board structure)
- [ ] Add `extraction_source` metadata: which sentence produced each extracted field
  
### 2.3 Commerce Fund & Auction Enhancement
- [ ] Fonds de Commerce: extract seller, buyer, location, activity, price, lease term
- [ ] Auctions: extract plaintiff type, property details, reservation price, court

### Expected Outcome
- [ ] Modification documents structured with before/after pairs
- [ ] Narrative cross-validation with procedural data
- [ ] Commerce funds: 0/32 → 20/32 (+20 with basic extraction)

---

## Phase 3: Quality Metadata & New Output Schema (Week 3)

### 3.1 Extraction Quality Metadata
Add to every record:
```json
{
  "extraction_metadata": {
    "version": "2.0",
    "fields_extracted": ["company_name", "capital_social", ...],
    "fields_missing": ["conditions_admission_vote"],
    "quality_score": 0.95,
    "confidence": {
      "company_name": 0.99,
      "capital_social": 0.95,
      "address": 0.75,
      "manager_names": 0.80
    },
    "warnings": ["address_possibly_incomplete", "amount_has_text_suffix"],
    "source_lines": {
      "company_name": 5,
      "capital_social": 15,
      "address": [9, 10]
    }
  }
}
```

### 3.2 Unified Output Schema
Replace type-specific structures with unified schema:
```json
{
  "document": {
    "id": "2003A0573SANB2",
    "type": "modification",
    "filing_date": "2003-12-01",
    "source": "jort",
    "version": 2
  },
  "company": {
    "name": "CHANTUNI S.A",
    "aliases": ["CHANTUNI"],
    "legal_form": "Societe Anonyme",
    "status": "active",
    "capital": {"amount": 420000, "currency": "TND", "source_line": 3},
    "headquarters": {...},
    "registration": {...},
    "management": {...}
  },
  "changes": [
    {
      "type": "capital_increase",
      "before": 100000,
      "after": 420000,
      "method": "decision",
      "confirmed": true
    }
  ],
  "entities": {
    "people": [{name: "X", title: "gérant", confidence: 0.9}],
    "addresses": [{raw: "X", city: "Y", confidence: 0.85}],
    "amounts": [{value: 420000, currency: "TND", type: "capital"}],
    "dates": [{iso: "2003-12-01", type: "filing"}]
  },
  "procedural": {
    "enregistrement": {...},
    "depot": {...},
    "assembly_date": "2003-11-15"
  },
  "extraction": {
    "quality_score": 0.95,
    "fields_found": 15,
    "fields_missing": 2,
    "warnings": []
  }
}
```

### 3.3 Output Options
- `--schema v1` — legacy format (for backward compatibility)
- `--schema v2` — new unified format
- `--schema v2-detailed` — v2 + detailed source line references

### Expected Outcome
- [ ] All records have quality metadata
- [ ] Per-field confidence scores enable filtering/ranking
- [ ] Source line references enable validation & debugging
- [ ] Backward-compatible export option for v1

---

## Testing & Validation (All Phases)

### Unit Tests
- [ ] Test `clean_amount()` with: "19.000D", "100.000 dinars", "Trente mille", "100,000", "100 000"
- [ ] Test `DENOMMEE_RE` with: "dénommée X", "dénommée : X", "dénommée: x" (lowercase)
- [ ] Test nested colon handling in A0010-style documents
- [ ] Test all new label variants added to data.json

### Integration Tests
- [ ] Rerun full 480-file corpus; verify no regressions
- [ ] Check specific failing files: T0101, A0010, T0083, G0059, all 20 modifications
- [ ] Validate schema migration: v1 output → v2 output shape correct

### Quality Metrics
```
Before:  361/385 (93.8%)
Target:  375+/385 (97%+)

Breakdown:
- SARL:   89 → 92 (100% if we fix T0101, A0010, T0083)
- SA:     7/7 ✅
- Mods:   265 → 275 (fix routing for addenda)
- Others: domain-specific improvements
```

---

## Implementation Order

**Week 1 (Phase 1):**
1. Fix address nesting + amount parsing
2. Add label variants
3. Fix DENOMMEE_RE
4. Add addendum routing
5. Rerun full corpus → target 95%+

**Week 2 (Phase 2):**
6. Modification change tracking
7. Enhanced narrative decomposition
8. Commerce fund/auction extractors
9. Rerun + validate

**Week 3 (Phase 3):**
10. Quality metadata generation
11. New schema output
12. Backward compatibility layer
13. Final validation + documentation

---

## Files to Modify

**Direct Changes:**
- `src/cleaners.py` — fix address, amount cleaners; add new cleaners
- `src/narrative.py` — fix DENOMMEE_RE, enhance decompose_narrative
- `src/classifier.py` — add addendum routing, enhance classify_document
- `data.json` — add label variants
- `src/structurer.py` — new structure_modification_enhanced, structure_addendum, etc.

**New Files:**
- `src/schema.py` — unified schema builder (v1 ↔ v2 converter)
- `test_v2_schema.py` — test suite for new schema

**Documentation:**
- `README.md` — updated architecture section
- `V2_CHANGELOG.md` — breaking changes, migration guide

---

## Known Unknowns (Requires Investigation)

- [ ] T0083 missing name — examine source file to understand why
- [ ] G0059 anonymous SUARL — confirm if no name is legitimate or data issue
- [ ] 15 modifications with real missing names — sample 3-5 and diagnose patterns

---

## Success Criteria

✅ **Phase 1 complete when:**
- All identified cleaner bugs fixed & tested
- Label variants added to data.json
- DENOMMEE_RE handles all observed patterns
- Addendum documents properly routed
- 95%+ coverage achieved

✅ **Phase 2 complete when:**
- Modification change tracking working (sample 20 files show correct before/after)
- Enhanced narrative extraction adds 20+ commerce fund records
- All entity types extracted with confidence scores

✅ **Phase 3 complete when:**
- Every record has extraction_metadata block
- Schema v2 produces correct JSON shape
- v1 compatibility mode works
- Documentation complete & examples provided

---

## Questions for User

Before proceeding:
1. Priority on v2 features? (Change tracking most valuable?)
2. Keep v1 schema compatibility, or full breaking change OK?
3. Timeline flexibility? Can defer Phase 3 (metadata) if needed?
4. What's the target use case for confidence scores?
