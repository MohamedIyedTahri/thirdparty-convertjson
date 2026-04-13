# convertjson (third-party parser)

Structured parser for JORT OCR text files.

This project ingests `.txt` notices and exports structured JSON with:
- document metadata
- extracted legal/company fields
- event classification
- optional spaCy French NLP enrichment (`event_model`)

## What is implemented

### 1) Notice-level parsing (major quality fix)
Input files often contain multiple notices. The pipeline now:
- cleans page/header OCR noise
- detects and splits issue text into individual notices
- parses each notice independently

This prevents mixed/truncated fields caused by parsing one whole issue as a single record.

### 2) OCR/noise cleaning
Text cleaning removes recurring artifacts such as:
- page headers/footers
- column break markers
- summary/table sections that pollute fields

### 3) Optional NLP enrichment (spaCy French)
When enabled (`--nlp`), each record receives:
- `primary_event`
- `event_subtype` (when detected)
- `secondary_events`
- `confidence`
- filtered entities (`people`, `organizations`, `places`)

## Repository structure

```text
convertjson/
├── data.json                  # schema (keywords, aliases, events)
├── src/
│   ├── main.py                # CLI + orchestration + notice splitting
│   ├── parser.py              # line/label parsing
│   ├── classifier.py          # label + document type + event rules
│   ├── cleaners.py            # value + text cleaning
│   ├── structurer.py          # normalized output structures
│   └── nlp_enrichment.py      # spaCy event/entity enrichment
├── convert_to_json.py         # legacy wrapper script
└── *.md                       # delivery and reference docs
```

## Requirements

- Python 3.10+
- Optional for NLP:
  - `spacy`
  - French model `fr_core_news_sm`

Install NLP dependencies:

```bash
pip install spacy
python -m spacy download fr_core_news_sm
```

## Usage

Run from project root (`third_party/convertjson`).

### A) Quick sample (single process)

```bash
python -m src.main /path/to/direct_text \
  --single --limit 1 \
  -d data.json \
  -o output_sample.json
```

### B) Full run (multiprocessing)

```bash
python -m src.main /path/to/direct_text \
  -d data.json \
  -o output_full.json
```

### C) NLP-enriched run

```bash
python -m src.main /path/to/direct_text \
  -d data.json \
  -o output_full_nlp.json \
  --nlp --nlp-model fr_core_news_sm
```

## CLI options

```text
python -m src.main [input_dir] [options]
```

- `input_dir`: source folder containing `.txt` files (recursive scan)
- `-o, --output`: output JSON path (default: `output_structured.json`)
- `-d, --data-json`: schema path (default: `<input_dir>/data.json`)
- `-w, --workers`: worker count (default: CPU count)
- `-s, --single`: disable multiprocessing
- `-l, --limit`: process only first N files
- `--nlp`: enable spaCy enrichment
- `--nlp-model`: spaCy model name (default: `fr_core_news_sm`)

## Output format

Top-level JSON:

```json
{
  "schema_version": "1.0",
  "parser": "structure-first-v1",
  "total": 123,
  "errors_count": 0,
  "records": [],
  "errors": []
}
```

Each record includes parsed fields and, when NLP is enabled:

```json
"event_model": {
  "primary_event": "constitution",
  "event_subtype": null,
  "secondary_events": ["nomination"],
  "confidence": 0.91,
  "nlp_enabled": true,
  "nlp_model": "fr_core_news_sm",
  "entities": {
    "people": [],
    "organizations": [],
    "places": []
  }
}
```

## Event taxonomy

The enrichment layer scores and predicts events such as:
- constitution
- modification
- liquidation
- dissolution
- vente
- cession
- nomination
- fusion
- transformation
- convocation
- rectificatif

Subtype examples:
- `capital_increase`
- `capital_decrease`
- `transfer_head_office`
- `management_change`
- `cession_parts`
- `auction`
- `commerce_fund`

## Notes and limitations

- OCR quality still impacts extraction quality.
- Entity extraction is precision-filtered; some borderline entities may be dropped by design.
- For very noisy files, rule-based fields may still be more reliable than free-form entity spans.

## Typical workflow

1. Run parser without NLP to validate core extraction.
2. Enable NLP and inspect `event_model` quality on a sample.
3. Run full corpus.
4. Build downstream QA checks on key fields (`company_name`, `headquarters`, `capital`, `primary_event`).
