from app import build_markdown, escape_dollars


def test_escape_dollars_preserves_text_and_escapes_both_signs():
    text = "under $50 million in assets, with costs of $4,000"

    escaped = escape_dollars(text)

    assert escaped == r"under \$50 million in assets, with costs of \$4,000"
    assert text == "under $50 million in assets, with costs of $4,000"


def test_markdown_download_contains_results_and_proposed_warning():
    result = {
        "summary": "The rule requires filing.",
        "applies_to_industry": "yes",
        "industry_reason": "Likely applies if you make more than 100 loans.",
        "document_type": "proposed",
        "affected": [],
        "changes": [{
            "claim": "Lenders must file quarterly.",
            "quote": "must file quarterly",
            "section": "Sec. 1",
            "change_type": "Requirement",
            "verified": True,
        }],
        "deadlines": [{
            "claim": "The filing begins July 1, 2027.",
            "quote": "July 1, 2027",
            "section": "Sec. 1",
            "deadline_type": "Effective date",
            "verified": True,
        }],
        "costs": [],
    }

    markdown = build_markdown(result)

    assert "# RuleChange Results" in markdown
    assert "Likely applies" in markdown
    assert "Proposed rule" in markdown
    assert "This is not final and may change." in markdown
    assert "**Requirement** - Lenders must file quarterly." in markdown
    assert "Quote verified" in markdown
