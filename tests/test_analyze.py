import json
from types import SimpleNamespace
from unittest.mock import patch

import pytest

import analyze


VALID_RESULT = {
    "is_regulation": True,
    "applies_to_industry": "yes",
    "industry_reason": "Likely applies if you operate as a lender making more than 100 loans a year.",
    "summary": "A lender reporting requirement.",
    "affected": [{"claim": "Lenders are affected.", "quote": "Lenders making over 100 loans a year", "section": "Sec. 1"}],
    "changes": [{"claim": "Reports are required quarterly.", "quote": "must report loan data quarterly", "section": "Sec. 1"}],
    "deadlines": [{"claim": "Reporting begins July 1, 2027.", "quote": "beginning July 1, 2027", "section": "Sec. 1"}],
    "costs": [],
}


def gemini_response(payload):
    candidate = SimpleNamespace(finish_reason="STOP")
    return SimpleNamespace(text=json.dumps(payload), candidates=[candidate])


def test_analyze_calls_gemini_only_with_key():
    with patch.object(analyze.genai, "Client") as client_class:
        client = client_class.return_value
        client.models.generate_content.return_value = gemini_response(VALID_RESULT)

        result = analyze.analyze_rule("Sec. 1. Test text.", "Community lending", "test-key")

    assert result == VALID_RESULT
    client_class.assert_called_once_with(api_key="test-key")


def test_missing_key():
    with pytest.raises(analyze.AnalysisError, match="GEMINI_API_KEY"):
        analyze.analyze_rule("Sec. 1. Test text.", "Other", "")


def test_invalid_json():
    with patch.object(analyze.genai, "Client") as client_class:
        client_class.return_value.models.generate_content.return_value = SimpleNamespace(
            text="not json",
            candidates=[SimpleNamespace(finish_reason="STOP")],
        )

        with pytest.raises(analyze.AnalysisError, match="invalid JSON"):
            analyze.analyze_rule("Sec. 1. Test text.", "Other", "test-key")


def test_validation_rejects_wrong_shape():
    with pytest.raises(analyze.AnalysisError):
        analyze.validate_result({"is_regulation": True})
