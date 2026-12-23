import json

import pytest

from analyze import validate_result
from app import CONTACT_EMAIL, EXAMPLES, EXAMPLES_DIR, GITHUB_URL, LINKEDIN_URL, load_example, section_label, what_this_means

CATEGORIES = ("affected", "changes", "deadlines", "penalties", "costs")


def test_two_examples_with_expected_buttons():
    assert [label for _, label in EXAMPLES] == [
        "Stove efficiency rule (Manufacturing)",
        "Small business lending rule (Community lending)",
    ]


@pytest.mark.parametrize("slug, industry", [
    ("stove_efficiency", "Manufacturing"),
    ("small_business_lending", "Community lending"),
])
def test_saved_example_is_valid_and_fully_verified(slug, industry):
    example = json.loads((EXAMPLES_DIR / f"{slug}.json").read_text())
    assert example["industry"] == industry
    assert example["source_url"].startswith("https://www.federalregister.gov/")

    result = example["result"]
    stripped = {key: value for key, value in result.items()}
    for key in CATEGORIES:
        stripped[key] = [{k: v for k, v in item.items() if k != "verified"} for item in result[key]]
    validate_result(stripped)  # raises if the saved result has the wrong shape

    items = [item for key in CATEGORIES for item in result[key]]
    assert items and all(item["verified"] for item in items)

    # Status comes from the Federal Register API (action: "Final rule.").
    assert result["document_type"] == "final"
    # "Who is affected" quotes come from SUMMARY or the final action, not procedural review.
    assert all(item["section"] in {"SUMMARY", "III. Final Action"} for item in result["affected"])


def test_load_example_reads_saved_file():
    assert load_example("stove_efficiency")["industry"] == "Manufacturing"


def test_section_sign_is_not_doubled():
    assert section_label("§ 430.32") == "§ 430.32"
    assert section_label("DATES") == "§ DATES"


def test_what_this_means_is_one_line():
    reason = "Likely applies if you made more than 100 loans last year. Smaller lenders are exempt."
    assert what_this_means("Lenders must report loan data quarterly.", reason) == "Likely applies if you made more than 100 loans last year."


def test_what_this_means_hidden_when_it_repeats_summary():
    summary = "Restaurants are required to post allergen notices at an estimated cost of $150 per location."
    reason = "Restaurants are required to post allergen notices."
    assert what_this_means(summary, reason) == ""
    assert what_this_means(summary, "") == ""


def test_footer_has_github_linkedin_and_email():
    assert GITHUB_URL == "https://github.com/JeshwantVana/RuleChange"
    assert "linkedin.com" in LINKEDIN_URL
    assert "@" in CONTACT_EMAIL


def test_load_example_sees_updated_file(tmp_path, monkeypatch):
    import app
    monkeypatch.setattr(app, "EXAMPLES_DIR", tmp_path)
    (tmp_path / "demo.json").write_text('{"industry": "Energy"}')
    assert app.load_example("demo")["industry"] == "Energy"
    (tmp_path / "demo.json").write_text('{"industry": "Manufacturing"}')
    assert app.load_example("demo")["industry"] == "Manufacturing"


def test_resolve_industry_uses_dropdown_choice():
    from app import resolve_industry
    assert resolve_industry("Healthcare", "ignored") == "Healthcare"
    assert resolve_industry("Select an industry") == ""


def test_resolve_industry_other_uses_typed_business():
    from app import CUSTOM_INDUSTRY_MAX, resolve_industry
    assert resolve_industry("Other", "  oil and   gas exploration ") == "oil and gas exploration"
    assert resolve_industry("Other", "   ") == ""
    assert len(resolve_industry("Other", "x" * 500)) == CUSTOM_INDUSTRY_MAX


def test_typed_industries_get_separate_cache_entries():
    from app import analysis_cache_key, resolve_industry
    text = "Some rule text."
    a = analysis_cache_key(text, resolve_industry("Other", "oil and gas"))
    b = analysis_cache_key(text, resolve_industry("Other", "fishing"))
    assert a != b
