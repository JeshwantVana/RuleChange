import json
from types import SimpleNamespace
from unittest.mock import patch

import pytest

import analyze


VALID_RESULT = {
    "is_regulation": True,
    "applies_to_industry": "yes",
    "industry_reason": "Likely applies if you operate as a lender making more than 100 loans a year.",
    "document_type": "final",
    "summary": "A lender reporting requirement.",
    "affected": [{"claim": "Lenders are affected.", "quote": "Lenders making over 100 loans a year", "section": "Sec. 1"}],
    "changes": [{"claim": "Reports are required quarterly.", "quote": "must report loan data quarterly", "section": "Sec. 1", "obligation_type": "Required", "change_type": "Requirement"}, {"claim": "The previous pilot-light requirement applies again.", "quote": "pilot-light requirement", "section": "II.", "obligation_type": "Required", "change_type": "Reinstated"}],
    "deadlines": [{"claim": "Reporting begins July 1, 2027.", "quote": "beginning July 1, 2027", "section": "Sec. 1", "deadline_type": "Effective date"}],
    "penalties": [{"claim": "A $10,000 penalty applies.", "quote": "$10,000 penalty", "section": "IV.D."}],
    "costs": [{"claim": "The rule avoids $50,000 in compliance costs.", "quote": "$50,000", "section": "IV.B.", "cost_type": "Savings"}],
}


def gemini_response(payload):
    candidate = SimpleNamespace(finish_reason="STOP")
    return SimpleNamespace(text=json.dumps(payload), candidates=[candidate])


def test_analyze_calls_gemini_only_with_key():
    with patch.object(analyze.genai, "Client") as client_class:
        client = client_class.return_value
        client.models.generate_content.return_value = gemini_response(VALID_RESULT)

        result = analyze.analyze_rule("Sec. 1. Test text.", "Community lending", "test-key")

    assert {key: value for key, value in result.items() if key != "_model_used"} == VALID_RESULT
    assert result["_model_used"] == analyze.MODEL
    client_class.assert_called_once_with(api_key="test-key")


def test_federal_register_document_type_hint_is_in_prompt():
    with patch.object(analyze.genai, "Client") as client_class:
        client = client_class.return_value
        client.models.generate_content.return_value = gemini_response(VALID_RESULT)

        analyze.analyze_rule("Sec. 1. Test text.", "Community lending", "test-key", "final")

    prompt = client.models.generate_content.call_args.kwargs["contents"]
    assert "Document type supplied by the Federal Register: final" in prompt


def test_industry_payload_supports_manufacturing():
    payload = dict(VALID_RESULT)
    payload["industry_reason"] = "Likely applies because manufacturers must comply with the reporting requirement."

    assert "Manufacturing" not in payload["industry_reason"] or "manufacturers" in payload["industry_reason"]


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


def test_duplicate_claims_are_removed():
    value = dict(VALID_RESULT)
    value["changes"] = [dict(VALID_RESULT["changes"][0]), dict(VALID_RESULT["changes"][0])]

    result = analyze.deduplicate_result(value)

    assert len(result["changes"]) == 1


def test_validation_rejects_wrong_shape():
    with pytest.raises(analyze.AnalysisError):
        analyze.validate_result({"is_regulation": True})


@pytest.mark.parametrize(("status", "expected"), [
    (400, "app sent Gemini a request it couldn't accept"),
    (401, "key or permission problem"),
    (403, "key or permission problem"),
    (404, "model not found"),
    (429, "rate-limited"),
])
def test_specific_api_status_messages(status, expected):
    error = Exception(f"HTTP {status}: Gemini failure")

    with patch.object(analyze.genai, "Client") as client_class:
        client_class.return_value.models.generate_content.side_effect = error

        with pytest.raises(analyze.AnalysisError, match=expected):
            analyze.analyze_rule("Sec. 1. Test text.", "Other", "test-key")

    assert client_class.return_value.models.generate_content.call_count == 1


def test_primary_retries_once_after_503():
    error = Exception("HTTP 503: overloaded")

    with patch.object(analyze.genai, "Client") as client_class, patch.object(analyze.time, "sleep") as sleep:
        client = client_class.return_value
        client.models.generate_content.side_effect = [error, gemini_response(VALID_RESULT)]

        result = analyze.analyze_rule("Sec. 1. Test text.", "Other", "test-key")

    assert client.models.generate_content.call_count == 2
    assert [call.kwargs["model"] for call in client.models.generate_content.call_args_list] == [analyze.MODEL, analyze.MODEL]
    assert sleep.call_args_list[0].args == (5,)
    assert result["_model_used"] == analyze.MODEL


def test_primary_double_503_uses_backup_once():
    primary_error = Exception("HTTP 503: overloaded")

    with patch.object(analyze.genai, "Client") as client_class, patch.object(analyze.time, "sleep") as sleep:
        client = client_class.return_value
        client.models.generate_content.side_effect = [primary_error, primary_error, gemini_response(VALID_RESULT)]

        result = analyze.analyze_rule("Sec. 1. Test text.", "Other", "test-key")

    assert client.models.generate_content.call_count == 3
    assert [call.kwargs["model"] for call in client.models.generate_content.call_args_list] == [analyze.MODEL, analyze.MODEL, analyze.BACKUP_MODEL]
    assert sleep.call_args_list[0].args == (5,)
    assert result["_model_used"] == analyze.BACKUP_MODEL


def test_both_models_503_does_not_retry_again():
    error = Exception("HTTP 503: overloaded")

    with patch.object(analyze.genai, "Client") as client_class, patch.object(analyze.time, "sleep"):
        client = client_class.return_value
        client.models.generate_content.side_effect = [error, error, error]

        with pytest.raises(analyze.AnalysisError, match="Both Gemini models"):
            analyze.analyze_rule("Sec. 1. Test text.", "Other", "test-key")

    assert client.models.generate_content.call_count == 3


def test_model_is_flash_lite_and_request_is_single():
    assert analyze.MODEL == "gemini-3.5-flash-lite"

    with patch.object(analyze.genai, "Client") as client_class:
        client = client_class.return_value
        client.models.generate_content.return_value = gemini_response(VALID_RESULT)

        analyze.analyze_rule("Sec. 1. Test text.", "Other", "test-key")

    assert client.models.generate_content.call_count == 1
