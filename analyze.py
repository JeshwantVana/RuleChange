import json
import time
from typing import Any, Optional

from google import genai
from google.genai import types

from prompts import SYSTEM_PROMPT, build_analysis_prompt


MODEL = "gemini-4-hydrogen"
MAX_TEXT_LENGTH = 50_000

ANALYSIS_TOOL = {
    "name": "return_rule_analysis",
    "description": "Return a validated analysis of pasted regulation text.",
    "input_schema": {
        "type": "object",
        "properties": {
            "is_regulation": {"type": "boolean"},
            "applies_to_industry": {"type": "string", "enum": ["yes", "no", "unclear"]},
            "industry_reason": {"type": "string"},
            "document_type": {"type": "string", "enum": ["proposed", "final", "unclear"]},
            "summary": {"type": "string"},
            "affected": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "claim": {"type": "string"},
                        "quote": {"type": "string"},
                        "section": {"type": "string"},
                    },
                    "required": ["claim", "quote", "section"],
                    "additionalProperties": False,
                },
            },
            "changes": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "claim": {"type": "string"},
                        "quote": {"type": "string"},
                        "section": {"type": "string"},
                        "change_type": {"type": "string", "enum": ["New", "Changed", "Removed", "Requirement"]},
                    },
                    "required": ["claim", "quote", "section", "change_type"],
                    "additionalProperties": False,
                },
            },
            "deadlines": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "claim": {"type": "string"},
                        "quote": {"type": "string"},
                        "section": {"type": "string"},
                        "deadline_type": {"type": "string", "enum": ["Comment deadline", "Effective date", "Compliance date", "Recurring", "Other"]},
                    },
                    "required": ["claim", "quote", "section", "deadline_type"],
                    "additionalProperties": False,
                },
            },
            "costs": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "claim": {"type": "string"},
                        "quote": {"type": "string"},
                        "section": {"type": "string"},
                    },
                    "required": ["claim", "quote", "section"],
                    "additionalProperties": False,
                },
            },
        },
        "required": [
            "is_regulation",
            "applies_to_industry",
            "industry_reason",
            "document_type",
            "summary",
            "affected",
            "changes",
            "deadlines",
            "costs",
        ],
        "additionalProperties": False,
    },
}


class AnalysisError(Exception):
    pass


def validate_result(value: Any) -> dict:
    if not isinstance(value, dict):
        raise AnalysisError("The API returned an invalid response format.")

    if not isinstance(value.get("is_regulation"), bool):
        raise AnalysisError("The API returned invalid regulation information.")

    if value.get("applies_to_industry") not in {"yes", "no", "unclear"}:
        raise AnalysisError("The API returned an invalid industry applicability result.")

    if not isinstance(value.get("industry_reason"), str):
        raise AnalysisError("The API returned an invalid industry reason.")

    if value.get("document_type") not in {"proposed", "final", "unclear"}:
        raise AnalysisError("The API returned an invalid document type.")

    if not isinstance(value.get("summary"), str):
        raise AnalysisError("The API returned an invalid summary.")

    for key in ("affected", "changes", "deadlines", "costs"):
        items = value.get(key)
        if not isinstance(items, list):
            raise AnalysisError(f"The API returned invalid {key} information.")

        for item in items:
            if not isinstance(item, dict):
                raise AnalysisError(f"The API returned an invalid {key} item.")
            required_fields = ["claim", "quote", "section"]
            if key == "changes":
                required_fields.append("change_type")
                if item.get("change_type") not in {"New", "Changed", "Removed", "Requirement"}:
                    raise AnalysisError("The API returned an invalid change type.")
            if key == "deadlines":
                required_fields.append("deadline_type")
                if item.get("deadline_type") not in {"Comment deadline", "Effective date", "Compliance date", "Recurring", "Other"}:
                    raise AnalysisError("The API returned an invalid deadline type.")
            if not all(isinstance(item.get(field), str) for field in required_fields):
                raise AnalysisError(f"The API returned an incomplete {key} item.")

    return value


def get_http_status(error: Exception) -> Optional[int]:
    for value in (
        getattr(error, "status_code", None),
        getattr(error, "code", None),
        getattr(getattr(error, "response", None), "status_code", None),
    ):
        try:
            status = int(value)
            if 100 <= status < 600:
                return status
        except (TypeError, ValueError):
            continue

    message = str(error)
    for status in (400, 401, 403, 404, 429, 500, 503):
        if str(status) in message:
            return status
    return None


def analyze_rule(regulation_text: str, industry: str, api_key: str) -> dict:
    if not api_key:
        raise AnalysisError("Missing Gemini API key. Add GEMINI_API_KEY to Streamlit secrets.")

    if len(regulation_text) > MAX_TEXT_LENGTH:
        raise AnalysisError("The regulation text is too long. Please use 50,000 characters or fewer.")

    client = genai.Client(api_key=api_key)

    for attempt in range(3):
        try:
            response = client.models.generate_content(
                model=MODEL,
                contents=build_analysis_prompt(regulation_text, industry),
                config=types.GenerateContentConfig(
                    system_instruction=SYSTEM_PROMPT,
                    temperature=0,
                    max_output_tokens=3000,
                    response_mime_type="application/json",
                    response_json_schema=ANALYSIS_TOOL["input_schema"],
                ),
            )
            break
        except Exception as error:
            status = get_http_status(error)
            message = str(error)

            if status in {500, 503} and attempt < 2:
                time.sleep(1 * (attempt + 1))
                continue

            if status == 400:
                raise AnalysisError("Gemini could not process this invalid request. Check the pasted text and try again.")
            if status in {401, 403}:
                raise AnalysisError("Gemini key or permission problem. Check GEMINI_API_KEY and API access.")
            if status == 404:
                raise AnalysisError("Gemini model not found. Check the configured model name.")
            if status == 429:
                raise AnalysisError("Gemini is rate-limited right now. Please wait and try again.")
            if status in {500, 503}:
                raise AnalysisError("Gemini is overloaded or unavailable right now. Please try again shortly.")
            if "timeout" in message.lower() or "timed out" in message.lower():
                raise AnalysisError("The Gemini request timed out. Please try again.")
            if "connection" in message.lower() or "network" in message.lower():
                raise AnalysisError("Could not connect to Gemini. Check your internet connection and try again.")
            raise AnalysisError("Gemini returned an API error. Please try again later.")

    finish_reason = getattr(response.candidates[0], "finish_reason", None) if getattr(response, "candidates", None) else None
    finish_reason_text = str(finish_reason).lower()
    if finish_reason_text and any(marker in finish_reason_text for marker in ("max", "length", "token")):
        raise AnalysisError("The response was cut off before it finished. Please shorten the regulation text.")

    text = getattr(response, "text", None)
    if not text:
        raise AnalysisError("Gemini did not return the expected structured analysis.")

    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        raise AnalysisError("Gemini returned invalid JSON.")

    return validate_result(payload)
