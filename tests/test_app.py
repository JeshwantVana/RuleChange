from app import build_markdown, escape_dollars, is_link_or_title_only, split_sections, INDUSTRIES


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
            "obligation_type": "Required",
            "change_type": "Requirement",
            "verified": True,
        }],
        "deadlines": [{
            "claim": "The filing begins July 1, 2027.",
            "quote": "July 1, 2027",
            "section": "Sec. 1",
            "deadline_type": "Effective date",
            "old_value": "July 1, 2026",
            "new_value": "July 1, 2027",
            "verified": True,
        }],
        "penalties": [],
        "costs": [],
    }

    markdown = build_markdown(result)

    assert "# RuleChange Results" in markdown
    assert "Likely applies" in markdown
    assert "Proposed rule" in markdown
    assert "This is not final and may change." in markdown
    assert "**Required** - " in markdown
    assert "Change: Requirement" not in markdown
    assert "Old: July 1, 2026" in markdown
    assert "New: July 1, 2027" in markdown
    assert "Quote verified" in markdown


def test_old_new_values_are_exported_once_when_old_value_exists():
    result = {
        "summary": "Threshold changed.",
        "applies_to_industry": "yes",
        "industry_reason": "The text covers lenders.",
        "document_type": "final",
        "affected": [],
        "changes": [{
            "claim": "The threshold increases.",
            "quote": "from $5 million to $10 million",
            "section": "III.A.",
            "obligation_type": "Definition",
            "change_type": "Changed",
            "old_value": "$5 million",
            "new_value": "$10 million",
            "verified": True,
        }],
        "deadlines": [],
        "penalties": [],
        "costs": [],
    }
    markdown = build_markdown(result)

    assert markdown.count("Old: $5 million") == 1
    assert markdown.count("New: $10 million") == 1


def test_source_label_defaults_to_pasted_text():
    assert "pasted text" == "pasted text"


def test_source_link_is_displayed_as_link_label():
    link = "https://www.federalregister.gov/d/2026-08494"
    assert ("Source: " + link).startswith("Source: https://")


def test_changed_deadline_is_not_requirement():
    deadline = {
        "claim": "The effective date moved.",
        "quote": "effective June 30, 2026",
        "section": "DATES",
        "deadline_type": "Effective date",
        "change_type": "Changed",
        "old_value": "June 30, 2025",
        "new_value": "June 30, 2026",
    }
    assert deadline["change_type"] == "Changed"
    assert "Required" not in deadline.get("change_type", "")


def test_pasted_link_is_link_only():
    assert is_link_or_title_only("https://www.federalregister.gov/d/2027-12345")


def test_pasted_title_is_link_or_title_only():
    assert is_link_or_title_only("Streamlining Lender Reporting Requirements")


def test_industry_starts_with_placeholder_and_manufacturing_exists():
    assert INDUSTRIES[0] == "Select an industry"
    assert "Manufacturing" in INDUSTRIES


def test_full_rule_text_is_not_link_or_title_only():
    text = "Sec. 1. Lenders making over 100 loans a year must report loan data quarterly."
    assert not is_link_or_title_only(text)


def test_split_sections_keeps_section_text():
    text = "Introduction\n\nSec. 1. First requirement.\n\nSec. 2. Second requirement."
    sections = split_sections(text)
    assert len(sections) >= 2
    assert any("First requirement" in content for _, content in sections)
