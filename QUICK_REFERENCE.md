# Quick Reference - JORT Parser v1 & v2

## Run v1 (Production)

```bash
# Full corpus (480 files, ~0.6 sec)
python -m src.main . -d data.json -o output_all.json

# Single file debug
python -c "from src.parser import parse_document; lines = open('file.txt').readlines(); result = parse_document(lines); print(result['fields'])"

# Single directory
python -m src.main ./001Journal_annonces2004 -d data.json -o test.json --single
```

## v1 Coverage

| Type | Count | Rate | Notes |
|---|---|---|---|
| SARL | 93 | 96% | 4 missing (G0059, A0010, T0101, T0083) |
| SA | 7 | 100% | ✅ Complete |
| Mod | 285 | 93% | 20 missing (mostly addenda) |
| **Total** | **385** | **94%** | Company docs only |

## v1 Known Issues

| Issue | Status | Impact |
|---|---|---|
| Address `{"raw": {"raw": ""}}` nesting | ❌ Unfixed | Visual |
| "19.000D" amount parsing | ❌ Unfixed | Low |
| "dénommée : X" lowercase | ❌ Unfixed | T0101 missing |
| Addendum routed to modification | ❌ Unfixed | Low |
| extract_company_name_enhanced regex | ✅ Fixed | Removed |

## v2 Plan (3 phases)

### Phase 1 (Week 1) — Bug Fixes
```
- Fix address nesting
- Fix amount parsing  
- Add missing label variants
- Fix DENOMMEE_RE
- Add addendum routing
→ Target: 95%+ coverage
```

### Phase 2 (Week 2) — Context-Aware
```
- Modification change tracking
- Enhanced narrative extraction
- Commerce fund/auction extractors
→ Target: 97% coverage
```

### Phase 3 (Week 3) — Metadata & Schema
```
- Quality scores per record
- Per-field confidence
- Unified v2 output schema
- Backward compatibility
→ Target: 99%+ coverage
```

## Convert v1 → v2

```bash
# Convert output_all.json to v2 schema
python v2/src/schema.py output_all.json output_v2.json
```

## Key Modules (v1)

| Module | Lines | Purpose |
|---|---|---|
| `parser.py` | 927 | Structure-first text parsing |
| `classifier.py` | 177 | Label normalization |
| `cleaners.py` | 630 | Value post-processing |
| `narrative.py` | 858 | Narrative decomposition |
| `structurer.py` | 430 | Document-type routing |

## Field Coverage by Type

**Constitution SA/SARL (95%+ success):**
- ✅ company_name, legal_form, capital_social, siège_social
- ⚠️ objet_social (65%), addresses (70%)
- ❌ conditions_admission, repartition_resultats

**Modifications (93% success):**
- ✅ company_name (from narrative)
- ✅ procedural info (dates, registration #)
- ❌ before/after changes not tracked

**Commerce Funds/Auctions (0% success):**
- 🔄 Narrative only; no structured extraction yet

## Debugging Checklist

```
[ ] File encodes as UTF-8 (not cp1252)
[ ] Parser output shows correct fields (use debug snippet)
[ ] Label classifies to known field (else goes to extra_fields)
[ ] Cleaner handles the value type (amount, date, address, etc.)
[ ] Structurer routes to correct doc type (check classify_document)
[ ] Final output has expected nesting (check structurer.py)
```

## Performance

- **Speed:** ~4,000 files/sec per core
- **Memory:** Constant per worker (streaming)
- **7M files:** ~8 min on 4 cores

## Add a Custom Cleaner

```python
# In src/cleaners.py:
def clean_my_field(raw: str) -> dict:
    """Custom cleaner for my_field."""
    return {"value": raw.strip(), "type": "custom"}

# Register in FIELD_CLEANERS:
FIELD_CLEANERS = {
    ...
    "my_field": clean_my_field,
}

# Now label "My Field :" will be cleaned automatically
```

## Add a Label Variant

```json
// In data.json:
{
  "fields": {
    "objet_social": [
      "Objet",
      "Objet social",
      "Activité",
      "Exploitation",  // ADD THIS
      "Acte"
    ]
  }
}
```

No code change needed — schema rebuilds at startup.

## Common Patterns

### Extract from single file
```python
from src.main import process_file
result = process_file((filepath, label_lookup, prefix_keys, events_schema))
print(result['company_info']['company_name'])
```

### Get coverage stats
```bash
python -c "
import json
data = json.load(open('output_all.json'))
mods = [r for r in data['records'] if 'Modification' in r['document_metadata']['document_type']]
with_name = sum(1 for r in mods if r.get('company_info',{}).get('company_name'))
print(f'{with_name}/{len(mods)} ({100*with_name//len(mods)}%)')
"
```

### Test classifier on a label
```python
from src.classifier import classify_label, build_label_lookup, _build_prefix_keys
import json
schema = json.load(open('data.json'))
lookup = build_label_lookup(schema)
keys = _build_prefix_keys(lookup)
print(classify_label("Objet social", lookup, keys))  # → "objet_social"
```

### Inspect parser on a problematic file
```python
from src.parser import parse_document
lines = open('file.txt', encoding='utf-8', errors='replace').read().splitlines()
result = parse_document(lines)
for label, value, line_num in result['fields'][:5]:
    print(f"Line {line_num}: {label!r:40} = {value!r:50}")
```

## v2 Schema Example

```json
{
  "document": {
    "id": "2003A0573SANB2",
    "type": "modification",
    "filing_date": null,
    "source": "jort",
    "version": 2.0
  },
  "company": {
    "name": "CHANTUNI S.A",
    "legal_form": "Societe Anonyme",
    "capital": {
      "amount": 420000,
      "currency": "TND",
      "confirmed": true
    },
    "headquarters": {
      "raw": "5014 Beni Hassen - Monastir",
      "city": "Monastir",
      "confidence": 0.85
    }
  },
  "changes": [
    {
      "type": "capital_increase",
      "before": 100000,
      "after": 420000,
      "confirmed": true
    }
  ],
  "extraction": {
    "quality_score": 0.95,
    "fields_found": 12,
    "fields_missing": ["objet_social"],
    "warnings": []
  }
}
```

---

**For details:** See `README.md` (v1) and `V2_PLAN.md` (v2)
