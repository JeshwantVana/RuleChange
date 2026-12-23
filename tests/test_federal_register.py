from types import SimpleNamespace
from unittest.mock import patch

import pytest
import requests

from federal_register import (
    FederalRegisterError,
    classify_document_type,
    clean_html,
    extract_document_number,
    load_federal_register,
)


def test_accepts_https_federal_register_document_link():
    link = "https://www.federalregister.gov/documents/2027/07/01/2027-12345/test-rule"
    assert extract_document_number(link) == "2027-12345"


def test_accepts_document_number_in_url_query():
    link = "https://www.federalregister.gov/documents/2026/12/18/2026-08494/rule-title?utm_source=test"
    assert extract_document_number(link) == "2026-08494"


def test_accepts_document_number_near_end_of_fragment():
    link = "https://www.federalregister.gov/d/2026-25249#2026-25249"
    assert extract_document_number(link) == "2026-25249"


def test_accepts_https_federalregister_domain_without_www():
    link = "https://federalregister.gov/d/2027-12345"
    assert extract_document_number(link) == "2027-12345"


@pytest.mark.parametrize("link", [
    "http://www.federalregister.gov/d/2027-12345",
    "https://example.com/documents/2027/07/01/2027-12345/test",
    "https://evil-federalregister.gov/d/2027-12345",
])
def test_rejects_non_https_or_wrong_host(link):
    with pytest.raises(FederalRegisterError):
        extract_document_number(link)


def test_clean_html_removes_tags_and_preserves_text():
    html = "<html><body><h1>Sec. 1</h1><p>Cost is $4,000.</p></body></html>"
    assert clean_html(html) == "Sec. 1\nCost is $4,000."


@pytest.mark.parametrize(("raw_type", "expected"), [
    ("Proposed Rule", "proposed"),
    ("Interim Final Rule", "interim_final"),
    ("Direct Final Rule", "direct_final"),
    ("Final Rule", "final"),
    ("Final Action", "final_action"),
    ("Notice", "notice"),
])
def test_document_type_mapping(raw_type, expected):
    assert classify_document_type(raw_type) == expected


@pytest.mark.parametrize(("action", "expected"), [
    ("Final rule.", "final"),
    ("Interim final rule; request for comments.", "interim_final"),
    ("Direct final rule.", "direct_final"),
    ("Final action; announcement of effective date.", "final_action"),
    ("Final amendment; final order.", "unclear"),
    ("", "unclear"),
])
def test_plain_rule_type_uses_action_field(action, expected):
    # The API returns type "Rule" for most rules; the action says which kind.
    assert classify_document_type("Rule", action) == expected


def test_specific_type_wins_over_action():
    assert classify_document_type("Proposed Rule", "Final rule.") == "proposed"


def test_loads_mock_document_and_text():
    document_response = SimpleNamespace(
        status_code=200,
        ok=True,
        headers={"Content-Type": "application/json"},
        text="",
        json=lambda: {
            "title": "Test Rule",
            "type": "Proposed Rule",
            "publication_date": "2027-07-01",
            "raw_text_url": "https://www.federalregister.gov/documents/test.txt",
        },
    )
    text_response = SimpleNamespace(
        status_code=200,
        ok=True,
        headers={"Content-Type": "text/plain"},
        text="Sec. 1. Test text with cost $4,000.",
    )

    with patch("federal_register.requests.get", side_effect=[document_response, text_response]):
        result = load_federal_register("https://www.federalregister.gov/d/2027-12345")

    assert result["title"] == "Test Rule"
    assert result["document_type"] == "proposed"
    assert result["publication_date"] == "2027-07-01"
    assert result["full_text"] == "Sec. 1. Test text with cost $4,000."


def test_missing_document():
    response = SimpleNamespace(status_code=404, ok=False)

    with patch("federal_register.requests.get", return_value=response):
        with pytest.raises(FederalRegisterError, match="not found"):
            load_federal_register("https://www.federalregister.gov/d/2027-99999")


def test_timeout():
    with patch("federal_register.requests.get", side_effect=requests.Timeout):
        with pytest.raises(FederalRegisterError, match="timed out"):
            load_federal_register("https://www.federalregister.gov/d/2027-12345")


def test_loader_reads_action_when_type_is_plain_rule():
    document_response = SimpleNamespace(
        status_code=200,
        ok=True,
        headers={"Content-Type": "application/json"},
        text="",
        json=lambda: {
            "title": "Energy Conservation Standards for Consumer Conventional Cooking Products",
            "type": "Rule",
            "action": "Final rule.",
            "publication_date": "2026-12-14",
            "raw_text_url": "https://www.federalregister.gov/documents/2026-25249.txt",
        },
    )
    text_response = SimpleNamespace(
        status_code=200, ok=True, headers={"Content-Type": "text/plain"}, text="SUMMARY: DOE is removing standards.",
    )
    with patch("federal_register.requests.get", side_effect=[document_response, text_response]):
        result = load_federal_register("https://www.federalregister.gov/d/2026-25249")
    assert result["document_type"] == "final"
