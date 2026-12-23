import json
import time
from typing import Any, Callable, Optional

from google import genai
from google.genai import types

from prompts import SYSTEM_PROMPT, build_analysis_prompt


MODEL = "gemini-3.5-flash-lite"
BACKUP_MODEL = "gemini-3.1-flash-lite"
MAX_OUTPUT_TOKENS = 16384
MAX_TEXT_LENGTH = 150_000

ANALYSIS_TOOL = {
    "name": "return_rule_analysis",
    "description": "Return a validated analysis of pasted regulation text.",
    "input_schema": {
        "type": "object",
        "properties": {
            "is_regulation": {"type": "boolean"},
            "applies_to_industry": {"type": "string", "enum": ["yes", "no", "unclear"]},
            "industry_reason": {"type": "string"},
            "document_type": {"type": "string", "enum": ["proposed", "interim_final", "direct_final", "final", "final_action", "notice", "unclear"]},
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
                        "obligation_type": {"type": "string", "enum": ["Required", "Prohibited", "Recommended", "Optional", "Definition", "No longer covered", "No longer required"]},
                        "change_type": {"type": "string", "enum": ["New", "Changed", "Removed", "Reinstated", "Requirement"]},
                        "old_value": {"type": "string"},
                        "new_value": {"type": "string"},
                    },
                    "required": ["claim", "quote", "section", "obligation_type", "change_type", "old_value", "new_value"],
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
                        "deadline_type": {"type": "string", "enum": ["Comment deadline", "Effective date", "Compliance date", "Filing deadline", "Recurring", "Other"]},
                        "change_type": {"type": "string", "enum": ["Changed"]},
                        "old_value": {"type": "string"},
                        "new_value": {"type": "string"},
                    },
                    "required": ["claim", "quote", "section", "deadline_type", "old_value", "new_value"],
                    "additionalProperties": False,
                },
            },
            "penalties": {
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
                        "cost_type": {"type": "string", "enum": ["Cost", "Savings"]},
                    },
                    "required": ["claim", "quote", "section", "cost_type"],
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
            "penalties",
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

    if value.get("document_type") not in {"proposed", "interim_final", "direct_final", "final", "final_action", "notice", "unclear"}:
        raise AnalysisError("The API returned an invalid document type.")

    if not isinstance(value.get("summary"), str):
        raise AnalysisError("The API returned an invalid summary.")

    for key in ("affected", "changes", "deadlines", "penalties", "costs"):
        items = value.get(key)
        if not isinstance(items, list):
            raise AnalysisError(f"The API returned invalid {key} information.")

        for item in items:
            if not isinstance(item, dict):
                raise AnalysisError(f"The API returned an invalid {key} item.")
            required_fields = ["claim", "quote", "section"]
            if key == "costs":
                required_fields.append("cost_type")
                if item.get("cost_type") not in {"Cost", "Savings"}:
                    raise AnalysisError("The API returned an invalid cost type.")
            if key == "changes":
                required_fields.extend(["obligation_type", "change_type", "old_value", "new_value"])
                if item.get("obligation_type") not in {"Required", "Prohibited", "Recommended", "Optional", "Definition", "No longer covered", "No longer required"}:
                    raise AnalysisError("The API returned an invalid obligation type.")
                if item.get("change_type") not in {"New", "Changed", "Removed", "Reinstated", "Requirement"}:
                    raise AnalysisError("The API returned an invalid change type.")
            if key == "deadlines":
                required_fields.extend(["deadline_type", "old_value", "new_value"])
                if item.get("deadline_type") not in {"Comment deadline", "Effective date", "Compliance date", "Filing deadline", "Recurring", "Other"}:
                    raise AnalysisError("The API returned an invalid deadline type.")
                if item.get("change_type", "") not in {"", "Changed"}:
                    raise AnalysisError("The API returned an invalid deadline change type.")
                if item.get("change_type") == "Changed":
                    if not item.get("old_value") or item.get("old_value") == "Not stated":
                        raise AnalysisError("Changed deadlines require an old value.")
                    if not item.get("new_value") or item.get("new_value") == "Not stated":
                        raise AnalysisError("Changed deadlines require a new value.")
            if not all(isinstance(item.get(field), str) for field in required_fields):
                raise AnalysisError(f"The API returned an incomplete {key} item.")

    return value


def deduplicate_result(result: dict) -> dict:
    for key in ("affected", "changes", "deadlines", "penalties", "costs"):
        seen = set()
        unique_items = []
        for item in result.get(key, []):
            signature = (
                item.get("claim", "").strip().lower(),
                item.get("quote", "").strip().lower(),
                item.get("section", "").strip().upper(),
            )
            if signature not in seen:
                seen.add(signature)
                unique_items.append(item)
        result[key] = unique_items
    return result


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


def analyze_rule(regulation_text: str, industry: str, api_key: str, document_type_hint: str = "", status_callback: Optional[Callable[[str], None]] = None, before_request: Optional[Callable[[], None]] = None) -> dict:
    if not api_key:
        raise AnalysisError("Missing Gemini API key. Add GEMINI_API_KEY to Streamlit secrets.")

    if len(regulation_text) > MAX_TEXT_LENGTH:
        raise AnalysisError("The regulation text is too long. Please use 150,000 characters or fewer.")

    client = genai.Client(api_key=api_key)
    prompt = build_analysis_prompt(regulation_text, industry)
    if document_type_hint in {"proposed", "interim_final", "direct_final", "final", "final_action", "notice"}:
        prompt += f"\n\nDocument type supplied by the Federal Register: {document_type_hint}. Use this instead of guessing."

    def request_model(model_name: str):
        if before_request:
            before_request()  # may raise AnalysisError, e.g. when the daily limit is reached
        print(f"MODEL: {model_name}")
        try:
            result = client.models.generate_content(
                model=model_name,
                contents=prompt,
                config=types.GenerateContentConfig(
                    system_instruction=SYSTEM_PROMPT,
                    temperature=0,
                    max_output_tokens=MAX_OUTPUT_TOKENS,
                    response_mime_type="application/json",
                    response_json_schema=ANALYSIS_TOOL["input_schema"],
                ),
            )
            print("HTTP_STATUS: 200")
            return result
        except Exception as error:
            status = get_http_status(error)
            print(f"HTTP_STATUS: {status}")
            raise

    try:
        response = request_model(MODEL)
        used_model = MODEL
    except AnalysisError:
        raise
    except Exception as error:
        status = get_http_status(error)
        message = str(error)

        print(f"ERROR_MESSAGE: {message}")
        if status not in {500, 503}:
            if status == 400:
                raise AnalysisError("The app sent Gemini a request it couldn't accept. This is an app problem, not your text.")
            if status in {401, 403}:
                raise AnalysisError("Gemini key or permission problem. Check GEMINI_API_KEY and API access.")
            if status == 404:
                raise AnalysisError("Gemini model not found. Check the configured model name.")
            if status == 429:
                raise AnalysisError("Gemini is rate-limited right now. Please wait and try again.")
            if "timeout" in message.lower() or "timed out" in message.lower():
                raise AnalysisError("The Gemini request timed out. Please try again.")
            if "connection" in message.lower() or "network" in message.lower():
                raise AnalysisError("Could not connect to Gemini. Check your internet connection and try again.")
            raise AnalysisError("Gemini returned an API error. Please try again later.")

        if status_callback:
            status_callback("Processing is taking longer than usual...")
        time.sleep(5)

        try:
            response = request_model(MODEL)
            used_model = MODEL
        except AnalysisError:
            raise
        except Exception as retry_error:
            retry_status = get_http_status(retry_error)
            print(f"ERROR_MESSAGE: {retry_error}")

            if retry_status not in {500, 503}:
                if retry_status == 400:
                    raise AnalysisError("The app sent Gemini a request it couldn't accept. This is an app problem, not your text.")
                if retry_status in {401, 403}:
                    raise AnalysisError("Gemini key or permission problem. Check GEMINI_API_KEY and API access.")
                if retry_status == 404:
                    raise AnalysisError("Gemini model not found. Check the configured model name.")
                if retry_status == 429:
                    raise AnalysisError("Gemini is rate-limited right now. Please wait and try again.")
                raise AnalysisError("The Gemini retry failed. Please try again shortly.")

            if status_callback:
                status_callback("Processing with an alternate service...")

            try:
                response = request_model(BACKUP_MODEL)
                used_model = BACKUP_MODEL
            except AnalysisError:
                raise
            except Exception as backup_error:
                backup_status = get_http_status(backup_error)
                print(f"ERROR_MESSAGE: {backup_error}")
                if backup_status in {500, 503}:
                    raise AnalysisError("Both Gemini models are overloaded right now. Please try again shortly.")
                if backup_status == 429:
                    raise AnalysisError("The Gemini backup model is rate-limited right now. Please try again shortly.")
                raise AnalysisError("The backup Gemini model could not complete the request.")

    finish_reason = getattr(response.candidates[0], "finish_reason", None) if getattr(response, "candidates", None) else None

    usage = getattr(response, "usage_metadata", None)
    print(f"MODEL: {used_model}")
    print("FINISH_REASON:", finish_reason)
    print("INPUT_TOKENS:", getattr(usage, "prompt_token_count", 0))
    print("THINKING_TOKENS:", getattr(usage, "thoughts_token_count", 0))
    print("OUTPUT_TOKENS:", getattr(usage, "candidates_token_count", 0))
    print("TOTAL_TOKENS:", getattr(usage, "total_token_count", 0))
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

    result = deduplicate_result(validate_result(payload))
    result["_model_used"] = used_model
    return result
