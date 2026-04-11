# JORT Parser v2 - Enhanced Version

**Status:** In development  
**Base Version:** v1.0 (frozen)  
**Target Launch:** Week of 2026-04-21

This directory contains the enhanced v2 parser with:
- ✅ Bug fixes (address nesting, amount parsing, routing)
- ✅ Context-aware modification tracking
- ✅ Quality/confidence metadata per record
- ✅ Unified output schema
- ✅ Backward compatibility with v1 format

---

## Quick Start (v2)

```bash
cd v2
python -m src.main . -d ../data.json -o output_v2.json --schema v2
```

**Flags:**
- `--schema v1` — output v1 format (default for compatibility)
- `--schema v2` — output new unified schema
- `--schema v2-detailed` — v2 with full source references

---

## Structure

```
v2/
├── README.md (this file)
├── src/
│   ├── __init__.py
│   ├── main.py          — v2 entry point (inherits from v1)
│   ├── schema.py        — NEW: unified schema builder
│   ├── cleaners_v2.py   — ENHANCED: fixed cleaners
│   ├── narrator_v2.py   — ENHANCED: better change tracking
│   ├── structurer_v2.py — ENHANCED: modification change tracking
│   └── test_v2.py       — NEW: validation suite
├── examples/
│   ├── schema_v2_example.json
│   └── migration_guide.md
└── CHANGELOG.md
```

---

## Phase Status

- [ ] Phase 1: Bug fixes & label variants (week 1)
- [ ] Phase 2: Change tracking & entity extraction (week 2)
- [ ] Phase 3: Quality metadata & unified schema (week 3)

---

## Key Changes from v1

### Breaking Changes
- New schema structure (optional, backward-compatible)
- Modified `decompose_narrative()` return signature

### Non-Breaking Changes
- Enhanced cleaners (handle more edge cases)
- Better label matching
- Addendum document type

### New Capabilities
- Before/after tracking for modifications
- Per-field confidence scores
- Source line references
- Extraction quality metrics

---

## Migration from v1

See `examples/migration_guide.md` for details on updating existing code or data pipelines.

For now, use `--schema v1` to output v1 format while v2 is in development.
