import re
from html.parser import HTMLParser
from urllib.parse import unquote, urlparse

import requests

from text_cleanup import clean_regulation_text


FEDERAL_REGISTER_HOSTS = {"federalregister.gov", "www.federalregister.gov"}


class FederalRegisterError(Exception):
    pass


class _HTMLTextExtractor(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []

    def handle_data(self, data):
        if data.strip():
            self.parts.append(data)

    def get_text(self):
        text = "\n".join(self.parts)
        text = re.sub(r"[ \t]+", " ", text)
        text = re.sub(r"\n\s*\n+", "\n\n", text)
        return text.strip()


def clean_html(html_text: str) -> str:
    return clean_regulation_text(html_text)


def extract_document_number(link: str) -> str:
    if not isinstance(link, str):
        raise FederalRegisterError("Enter a valid Federal Register link.")

    link = link.strip()
    parsed = urlparse(link)

    if parsed.scheme != "https":
        raise FederalRegisterError("Use an https Federal Register link.")
    if parsed.hostname not in FEDERAL_REGISTER_HOSTS:
        raise FederalRegisterError("Only federalregister.gov links are accepted.")

    full_url = unquote(link)
    patterns = (
        r"(?:^|/|[?&#=])([0-9]{4}-[0-9]+)(?:[/?#&]|$)",
        r"([0-9]{4}-[0-9]+)",
    )
    for pattern in patterns:
        match = re.search(pattern, full_url, re.IGNORECASE)
        if match:
            return match.group(1)

    raise FederalRegisterError("Could not find a document number in that Federal Register link.")


def _get_json(url: str, timeout: int = 20):
    try:
        response = requests.get(url, timeout=timeout)
    except requests.Timeout:
        raise FederalRegisterError("The Federal Register request timed out. Please try again.")
    except requests.RequestException:
        raise FederalRegisterError("Could not connect to the Federal Register. Please try again.")

    if response.status_code == 404:
        raise FederalRegisterError("That Federal Register document was not found.")
    if not response.ok:
        raise FederalRegisterError("The Federal Register returned an error. Please try again later.")

    try:
        return response.json()
    except ValueError:
        raise FederalRegisterError("The Federal Register returned invalid data.")


# The API's "type" is often just "Rule", so the specific kind of rule is read
# from its "action" field (e.g. "Final rule." or "Interim final rule; request
# for comments."). More specific phrases are checked first.
ACTION_PREFIXES = (
    ("interim final rule", "interim_final"),
    ("direct final rule", "direct_final"),
    ("proposed rule", "proposed"),
    ("final rule", "final"),
    ("final action", "final_action"),
)


def classify_document_type(raw_type: str, action: str = "") -> str:
    from_type = _classify_type(raw_type)
    if from_type != "unclear":
        return from_type
    normalized_action = str(action or "").strip().lower()
    for prefix, document_type in ACTION_PREFIXES:
        if normalized_action.startswith(prefix):
            return document_type
    return "unclear"


def _classify_type(raw_type: str) -> str:
    normalized = str(raw_type or "").strip().lower()
    if normalized == "proposed rule":
        return "proposed"
    if normalized == "interim final rule":
        return "interim_final"
    if normalized == "direct final rule":
        return "direct_final"
    if normalized == "final rule":
        return "final"
    if normalized == "final action":
        return "final_action"
    if normalized == "notice":
        return "notice"
    return "unclear"


def load_federal_register(link: str, timeout: int = 20) -> dict:
    document_number = extract_document_number(link)

    document = _get_json(
        f"https://www.federalregister.gov/api/v1/documents/{document_number}.json",
        timeout=timeout,
    )

    title = str(document.get("title") or "Title not available")
    document_type = classify_document_type(document.get("type") or "", document.get("action") or "")

    publication_date = str(document.get("publication_date") or "")

    full_text = ""
    content_urls = (
        document.get("raw_text_url"),
        document.get("body_html_url"),
        document.get("full_text_xml_url"),
        document.get("html_url"),
    )

    for content_url in content_urls:
        if not content_url:
            continue
        try:
            response = requests.get(content_url, timeout=timeout)
        except requests.Timeout:
            raise FederalRegisterError("The Federal Register text request timed out. Please try again.")
        except requests.RequestException:
            continue

        if not response.ok:
            continue

        content_type = response.headers.get("Content-Type", "")
        content_url_lower = str(content_url).lower()
        if "html" in content_type or content_url_lower.endswith(".htm"):
            full_text = clean_html(response.text)
        elif "xml" in content_type or content_url_lower.endswith(".xml"):
            full_text = clean_html(response.text)
        else:
            full_text = response.text.strip()

        if full_text:
            break

    if not full_text:
        raise FederalRegisterError("The Federal Register document text could not be loaded.")

    return {
        "document_number": document_number,
        "title": title,
        "document_type": document_type,
        "publication_date": publication_date,
        "full_text": full_text,
    }
