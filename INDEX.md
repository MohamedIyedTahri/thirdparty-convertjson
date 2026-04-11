# JORT Parser - Complete Documentation Index

## 📋 Overview Documents

### [DELIVERY_SUMMARY.md](./DELIVERY_SUMMARY.md) ← **START HERE**
Executive summary of what's delivered:
- v1 completion status (93.8% coverage, 361/385 docs)
- v2 3-phase plan overview
- Recommendations for next steps

### [README.md](./README.md) ← **v1 COMPLETE REPORT**
Comprehensive v1 documentation:
- Performance metrics & field coverage
- Architecture & processing pipeline
- Known bugs & fixes (with status)
- API reference & testing procedures
- Data quality notes

### [V2_PLAN.md](./V2_PLAN.md) ← **v2 SPECIFICATION**
Detailed 3-week implementation plan:
- Phase 1: Bug fixes (target 95%)
- Phase 2: Context-aware features (target 97%)
- Phase 3: Quality metadata (target 99%)
- Testing strategy & success criteria
- Questions for user before proceeding

### [QUICK_REFERENCE.md](./QUICK_REFERENCE.md)
Developer quick reference:
- Command-line examples
- Key module summary
- Common patterns
- Debugging checklist

---

## 🔧 Code Structure

### v1 (Production-Ready)
```
src/
├── main.py           — CLI entry point
├── parser.py         — Structure-first parsing (927 lines)
├── classifier.py     — Label normalization (177 lines)
├── cleaners.py       — Value post-processing (630 lines)
├── narrative.py      — Narrative decomposition (858 lines)
├── structurer.py     — Document routing (430 lines)
└── utils.py          — Helpers
```

Run: `python -m src.main . -d data.json -o output_all.json`

### v2 (In Development)
```
v2/
├── README.md         — v2 quick start
└── src/
    ├── __init__.py
    └── schema.py     — Unified schema builder (ready to use)
```

Status: Phase 0 (documentation + schema builder ready)

---

## 📊 Current Status

### v1 Coverage: 93.8% (361/385 company docs)
- ✅ Constitution SA: 7/7 (100%)
- ✅ Constitution SARL: 89/93 (95.7%)
- ✅ Modifications: 265/285 (93.0%)
- ℹ️ Other types: 0/68 (intentional — auctions, leases, associations)

### v1 Issues
- ✅ Fixed: Nested colons, sentence boundaries, multi-line truncation, broken regex
- ❌ Unfixed: Address nesting, amount parsing, DENOMMEE_RE, 24 missing names (documented)

### v2 Roadmap
- [ ] Phase 1 — Bug fixes (→ 95%)
- [ ] Phase 2 — Change tracking (→ 97%)
- [ ] Phase 3 — Metadata & schema (→ 99%)

---

## 🚀 Getting Started

### Run v1 Now
```bash
python -m src.main . -d data.json -o output_all.json
# 480 files → ~0.6 seconds
# Output: 361/385 company docs extracted (93.8%)
```

### Plan v2 Implementation
1. Read `V2_PLAN.md` (implementation specification)
2. Review `DELIVERY_SUMMARY.md` (next steps recommendations)
3. Decide on Phase 1/2/3 timeline
4. Begin Phase 1 for immediate 95%+ improvement

### Convert to v2 Schema
```bash
python v2/src/schema.py output_all.json output_v2.json
```

---

## 📖 Document Guide

| Document | Purpose | For Whom |
|---|---|---|
| DELIVERY_SUMMARY | What's delivered, next steps | Decision makers |
| README | Complete v1 report & API | Developers |
| V2_PLAN | Implementation specification | Implementation team |
| QUICK_REFERENCE | Commands & common patterns | Daily users |
| This file (INDEX) | Navigate all docs | Everyone |

---

## 🎯 Quick Navigation

**I want to...**

- **Run the parser now** → See `QUICK_REFERENCE.md` (Run v1 section)
- **Understand the architecture** → See `README.md` (Architecture section)
- **Plan v2 implementation** → See `V2_PLAN.md` (Full document)
- **Debug a specific file** → See `QUICK_REFERENCE.md` (Debugging checklist)
- **Extend with custom cleaners** → See `README.md` (Extending section)
- **Understand known issues** → See `README.md` (Known Limitations) or `QUICK_REFERENCE.md` (Known Issues table)
- **See performance metrics** → See `README.md` (v1 Performance Metrics) or `DELIVERY_SUMMARY.md`

---

## 📋 Checklist for v2 Implementation

Use this to track progress:

- [ ] Read `DELIVERY_SUMMARY.md` (20 min)
- [ ] Read `V2_PLAN.md` (30 min)
- [ ] Review current code architecture (`README.md` Architecture section)
- [ ] Decide on Phase 1/2/3 timeline
- [ ] Assign owners (bug fixes, change tracking, metadata)
- [ ] Begin Phase 1: Bug fixes
  - [ ] Address nesting (cleaners.py)
  - [ ] Amount parsing (cleaners.py)
  - [ ] DENOMMEE_RE (narrative.py)
  - [ ] Label variants (data.json)
  - [ ] Addendum routing (classifier.py)
- [ ] Rerun corpus; measure improvement
- [ ] Proceed to Phase 2 & 3

---

**Last Updated:** 2026-04-11
**Version:** v1.0 Complete + v2 Specification Ready
**Coverage:** 361/385 (93.8%)
