#!/usr/bin/env python3
"""
Intelligent JORT parser analyzer - uses Claude to understand why parsing fails
and suggests improvements (with Ollama/OpenAI-compatible API)
"""
import json
import sys
import re
import os
from pathlib import Path
from datetime import datetime
from dotenv import load_dotenv
from openai import OpenAI

# Load from .env file
load_dotenv()

# Get config from environment or .env
api_key = os.getenv("OPENAI_API_KEY")
api_base = os.getenv("OPENAI_BASE_URL", "https://ollama.com/v1")
model = os.getenv("OPENAI_MODEL", "gpt-oss:120b-cloud")

if not api_key:
    print("\n❌ ERROR: OPENAI_API_KEY not set in .env\n")
    print("📋 Create a .env file in D:\\rayen\\ with:\n")
    print("OPENAI_API_KEY=your-key")
    print("OPENAI_BASE_URL=https://ollama.com/v1")
    print("OPENAI_MODEL=gpt-oss:120b-cloud\n")
    sys.exit(1)

print(f"✅ Using model: {model}")
print(f"✅ API endpoint: {api_base}\n")

client = OpenAI(api_key=api_key, base_url=api_base)

def collect_failures(limit=50):
    """Collect documents that failed to parse well"""
    import subprocess

    # Run parser
    result = subprocess.run(
        [sys.executable, "-m", "src.main",
         "001Journal_annonces2004",
         "--single",
         "--limit", str(limit),
         "-d", "data.json",
         "-o", "temp_output.json"],
        capture_output=True,
        text=True
    )

    if result.returncode != 0:
        print(f"Parser failed: {result.stderr}")
        return []

    # Load results
    with open("temp_output.json", encoding="utf-8") as f:
        data = json.load(f)

    records = data.get("records", [])
    failures = []

    for record in records:
        company_info = record.get("company_info", {})

        # Identify failures
        if not company_info.get("company_name"):
            failures.append({
                "file": record.get("document_metadata", {}).get("file_name"),
                "issue": "missing_company_name",
                "content": record.get("content", "")[:500],
                "parsed_fields": company_info
            })

        if not company_info.get("headquarters") and record.get("content"):
            failures.append({
                "file": record.get("document_metadata", {}).get("file_name"),
                "issue": "missing_address",
                "content": record.get("content", "")[:500],
                "parsed_fields": company_info
            })

        if not company_info.get("capital") and record.get("content"):
            failures.append({
                "file": record.get("document_metadata", {}).get("file_name"),
                "issue": "missing_capital",
                "content": record.get("content", "")[:500],
                "parsed_fields": company_info
            })

    return failures[:10]  # Return top 10 failures for analysis

def analyze_with_claude(failures):
    """Use Claude to understand why parsing fails and suggest fixes"""

    if not failures:
        print("No failures to analyze")
        return

    conversation_history = []

    # Turn 1: Analyze the failures
    print("\n" + "="*70)
    print("ANALYZING PARSING FAILURES WITH CLAUDE")
    print("="*70)

    failure_summary = json.dumps(failures[:5], indent=2, ensure_ascii=False)

    message1 = f"""I have a JORT (Tunisian legal document) parser that extracts structured data.
Here are 5 documents where parsing FAILED:

{failure_summary}

Analyze these failures:
1. What patterns do you see in the raw content that the parser missed?
2. What extraction strategies would work better?
3. Are there specific French/Arabic legal terms causing issues?
"""

    conversation_history.append({"role": "user", "content": message1})

    response1 = client.chat.completions.create(
        model=model,
        max_tokens=1000,
        messages=[
            {
                "role": "system",
                "content": """You are an expert in text parsing and data extraction from legal documents.
Analyze parsing failures and suggest concrete, actionable improvements.
Focus on: regex patterns, word boundaries, French legal terminology, number formats."""
            }
        ] + conversation_history
    )

    analysis = response1.choices[0].message.content
    conversation_history.append({"role": "assistant", "content": analysis})

    print("\n📊 CLAUDE'S ANALYSIS:")
    print("-" * 70)
    print(analysis)

    # Turn 2: Get specific improvement suggestions
    print("\n" + "-" * 70)
    print("GETTING SPECIFIC IMPROVEMENTS...")
    print("-" * 70)

    message2 = """Based on your analysis, provide:

1. **Better regex patterns** for:
   - Company names (French/Arabic uppercase patterns)
   - Addresses (Tunisian cities and street keywords)
   - Capital amounts (dinars, different number formats)

2. **Alternative extraction methods** if regex fails:
   - Context-aware extraction (looking at surrounding lines)
   - Keyword-based lookup from headers

3. **Priority fixes** (rank by impact)

Format each as Python code snippets I can test."""

    conversation_history.append({"role": "user", "content": message2})

    response2 = client.chat.completions.create(
        model=model,
        max_tokens=1500,
        messages=[
            {
                "role": "system",
                "content": """You are an expert in text parsing and data extraction from legal documents.
Provide concrete, testable Python code snippets for improvements."""
            }
        ] + conversation_history
    )

    improvements = response2.choices[0].message.content
    conversation_history.append({"role": "assistant", "content": improvements})

    print("\n🔧 SUGGESTED IMPROVEMENTS:")
    print(improvements)

    # Turn 3: Get performance impact estimate
    message3 = """Based on these improvements, estimate:
1. Which fix would have the BIGGEST impact (highest improvement %)?
2. Estimated coverage improvement for each field (company_name, address, capital)
3. Any risks or edge cases to watch for?

Give concrete percentages and explain your reasoning."""

    conversation_history.append({"role": "user", "content": message3})

    response3 = client.chat.completions.create(
        model=model,
        max_tokens=800,
        messages=[
            {
                "role": "system",
                "content": """You are an expert in text parsing and data extraction from legal documents.
Provide realistic estimates based on domain knowledge of Tunisian legal documents."""
            }
        ] + conversation_history
    )

    impact = response3.choices[0].message.content

    print("\n📈 EXPECTED IMPROVEMENTS:")
    print("-" * 70)
    print(impact)

    # Save conversation
    report = {
        "timestamp": datetime.now().isoformat(),
        "failures_analyzed": len(failures),
        "conversation": [
            {"turn": 1, "analysis": analysis},
            {"turn": 2, "improvements": improvements},
            {"turn": 3, "impact": impact}
        ]
    }

    with open("analysis_report.json", "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, ensure_ascii=False)

    print("\n✅ Report saved to: analysis_report.json")
    print("="*70 + "\n")

if __name__ == "__main__":
    limit = int(sys.argv[1]) if len(sys.argv) > 1 else 50
    print(f"Collecting parsing failures from {limit} documents...")
    failures = collect_failures(limit)
    print(f"Found {len(failures)} failure cases to analyze\n")
    analyze_with_claude(failures)
