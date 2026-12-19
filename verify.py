import re
import unicodedata


CURLY_TO_STRAIGHT = str.maketrans({
    "\u2018": "'",
    "\u2019": "'",
    "\u201c": '"',
    "\u201d": '"',
})


def normalize_for_quote_match(text: str) -> str:
    if not isinstance(text, str):
        return ""

    normalized = unicodedata.normalize("NFKC", text)
    normalized = normalized.translate(CURLY_TO_STRAIGHT)
    normalized = re.sub(r"\s+", " ", normalized)
    return normalized.strip()


def quote_is_verified(source: str, quote: str) -> bool:
    if not isinstance(quote, str) or not quote.strip():
        return False

    normalized_source = normalize_for_quote_match(source)
    normalized_quote = normalize_for_quote_match(quote)
    if not normalized_quote:
        return False

    return normalized_quote in normalized_source


def verify_claim_quotes(source: str, result: dict) -> dict:
    for key in ("affected", "changes", "deadlines", "penalties", "costs"):
        for item in result.get(key, []):
            item["verified"] = quote_is_verified(source, item.get("quote", ""))
    return result
