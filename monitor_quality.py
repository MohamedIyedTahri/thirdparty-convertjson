#!/usr/bin/env python3
"""
Quality monitor for JORT parser - runs periodic checks on parsing accuracy
"""
import json
import sys
from pathlib import Path
from datetime import datetime

def monitor_parser(input_dir="001Journal_annonces2004", limit=50):
    """Run parser on sample and measure quality metrics"""

    # Run parser on sample
    import subprocess
    result = subprocess.run(
        [
            sys.executable, "-m", "src.main",
            input_dir,
            "--single",
            "--limit", str(limit),
            "-d", "data.json",
            "-o", "quality_check_output.json"
        ],
        capture_output=True,
        text=True
    )

    if result.returncode != 0:
        print(f"Parser failed: {result.stderr}")
        return None

    # Load and analyze results
    try:
        with open("quality_check_output.json", encoding="utf-8") as f:
            data = json.load(f)
    except Exception as e:
        print(f"Failed to read output: {e}")
        return None

    records = data.get("records", [])
    total = len(records)

    if total == 0:
        print("No records parsed")
        return None

    # Calculate metrics
    metrics = {
        "timestamp": datetime.now().isoformat(),
        "total_documents": total,
        "errors": data.get("errors_count", 0),
        "success_rate": ((total - data.get("errors_count", 0)) / total * 100) if total > 0 else 0,
    }

    # Field coverage
    has_company_name = sum(1 for r in records if r.get("company_info", {}).get("company_name"))
    has_address = sum(1 for r in records if r.get("company_info", {}).get("headquarters"))
    has_capital = sum(1 for r in records if r.get("company_info", {}).get("capital"))

    metrics["field_coverage"] = {
        "company_name_pct": round(has_company_name / total * 100, 1) if total > 0 else 0,
        "address_pct": round(has_address / total * 100, 1) if total > 0 else 0,
        "capital_pct": round(has_capital / total * 100, 1) if total > 0 else 0,
    }

    # Document types
    doc_types = {}
    for r in records:
        dtype = r.get("document_metadata", {}).get("document_type", "unknown")
        doc_types[dtype] = doc_types.get(dtype, 0) + 1

    metrics["document_types"] = doc_types

    # Print report
    print("\n" + "="*60)
    print(f"JORT PARSER QUALITY CHECK - {metrics['timestamp']}")
    print("="*60)
    print(f"Documents processed: {metrics['total_documents']}")
    print(f"Errors: {metrics['errors']}")
    print(f"Success rate: {metrics['success_rate']:.1f}%")
    print(f"\nField Coverage:")
    print(f"  Company Name: {metrics['field_coverage']['company_name_pct']:.1f}%")
    print(f"  Address: {metrics['field_coverage']['address_pct']:.1f}%")
    print(f"  Capital: {metrics['field_coverage']['capital_pct']:.1f}%")
    print(f"\nDocument Types: {dict(doc_types)}")
    print("="*60 + "\n")

    # Save to log
    log_file = Path("quality_metrics.jsonl")
    with open(log_file, "a", encoding="utf-8") as f:
        f.write(json.dumps(metrics) + "\n")

    # Alert if success rate drops below 90%
    if metrics["success_rate"] < 90:
        print(f"⚠️  WARNING: Success rate dropped to {metrics['success_rate']:.1f}%")
        return False

    return True

if __name__ == "__main__":
    success = monitor_parser(limit=int(sys.argv[1]) if len(sys.argv) > 1 else 50)
    sys.exit(0 if success else 1)
