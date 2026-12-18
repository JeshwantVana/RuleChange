import json
import sys

import streamlit as st

from analyze import AnalysisError, analyze_rule


def main():
    try:
        api_key = str(st.secrets["GEMINI_API_KEY"]).strip()
    except (KeyError, FileNotFoundError):
        print("Missing GEMINI_API_KEY in Streamlit secrets.")
        sys.exit(1)

    with open("tests/sample_rules.json", "r", encoding="utf-8") as handle:
        samples = json.load(handle)

    for sample in samples:
        print(f"\nRule {sample['id']}: {sample['text']}")
        print("Expected:", "; ".join(sample["expected"]))
        try:
            actual = analyze_rule(sample["text"], sample["industry"], api_key)
            print("Actual:", json.dumps(actual, ensure_ascii=False, indent=2))
        except AnalysisError as error:
            print("Actual error:", str(error))


if __name__ == "__main__":
    main()
