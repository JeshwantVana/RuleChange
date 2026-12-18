import json
from typing import Any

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
                    },
                    "required": ["claim", "quote", "section"],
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
                    },
                    "required": ["claim", "quote", "section"],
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

    if not isinstance(value.get("summary"), str):
        raise AnalysisError("The API returned an invalid summary.")

    for key in ("affected", "changes", "deadlines", "costs"):
        items = value.get(key)
        if not isinstance(items, list):
            raise AnalysisError(f"The API returned invalid {key} information.")

        for item in items:
            if not isinstance(item, dict):
                raise AnalysisError(f"The API returned an invalid {key} item.")
            if not all(isinstance(item.get(field), str) for field in ("claim", "quote", "section")):
                raise AnalysisError(f"The API returned an incomplete {key} item.")

    return value


def analyze_rule(regulation_text: str, industry: str, api_key: str) -> dict:
    if not api_key:
        raise AnalysisError("Missing Gemini API key. Add GEMINI_API_KEY to Streamlit secrets.")

    if len(regulation_text) > MAX_TEXT_LENGTH:
        raise AnalysisError("The regulation text is too long. Please use 50,000 characters or fewer.")

    try:
        client = genai.Client(api_key=api_key)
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
    except Exception as error:
        message = str(error).lower()
        if "401" in message or "403" in message or "api key" in message or "authentication" in message:
            raise AnalysisError("The Gemini API key is invalid or unauthorized.")
        if "429" in message or "rate limit" in message or "resource exhausted" in message:
            raise AnalysisError("Gemini is rate-limited right now. Please wait and try again.")
        if "timeout" in message or "timed out" in message:
            raise AnalysisError("The Gemini request timed out. Please try again.")
        if "connection" in message or "network" in message:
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
