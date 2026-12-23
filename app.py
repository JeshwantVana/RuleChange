import copy
import hashlib
import html
import json
import re
from pathlib import Path

import streamlit as st

from analyze import AnalysisError, MAX_TEXT_LENGTH, analyze_rule
from federal_register import FederalRegisterError, load_federal_register
from text_cleanup import clean_regulation_text, split_rule_sections, top_level_sections, choose_sections, estimate_tokens, selection_report
from usage_limit import LIMIT_MESSAGE, DailyLimiter
from verify import verify_claim_quotes


def split_sections(text: str) -> list[tuple[str, str]]:
    matches = list(__import__("re").finditer(r"(?m)^\s*(Sec(?:tion)?\.?.*|[A-Z][A-Z0-9 &(),.-]{3,}:?)\s*$", text))
    if len(matches) < 2:
        chunks = [part.strip() for part in text.split("\n\n") if part.strip()]
        return [(f"Section {index}", chunk) for index, chunk in enumerate(chunks, start=1)]

    sections = []
    for index, match in enumerate(matches):
        start = match.start()
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        heading = match.group(1).strip()
        sections.append((heading, text[start:end].strip()))
    return sections


def is_link_or_title_only(text: str) -> bool:
    stripped = text.strip()
    if not stripped:
        return False
    if re_url := __import__("re").match(r"^https?://", stripped):
        return True
    if "\n" not in stripped and len(stripped) <= 220:
        return not any(marker in stripped.lower() for marker in (" sec.", "section ", "must ", " shall ", " may "))
    return False


def escape_dollars(text: str) -> str:
    """Escape dollar signs only for Streamlit display, not stored data."""
    return text.replace("$", r"\$")


INDUSTRIES = [
    "Select an industry",
    "Community lending",
    "Energy",
    "Healthcare",
    "Manufacturing",
    "Restaurants",
    "Technology",
    "Other",
]


def html_text(text) -> str:
    """Escape text for our HTML snippets. "$" becomes an entity so Streamlit
    doesn't treat it as math and no backslash shows up on screen."""
    return html.escape(str(text)).replace("$", "&#36;")


def pill(text: str, tone: str = "neutral") -> str:
    """Small colored label. Text is HTML-escaped; dollars escaped for Streamlit markdown."""
    return f'<span class="rc-pill rc-{tone}">{html_text(str(text))}</span>'


def section_heading(number: str, title: str, subtitle: str = "", anchor: str = "") -> None:
    id_attr = f' id="{anchor}"' if anchor else ""
    sub = f'<p class="rc-step-sub">{html.escape(subtitle)}</p>' if subtitle else ""
    st.markdown(
        f'<div class="rc-step"{id_attr}><span class="rc-step-num">{number}</span>'
        f'<div><h3 class="rc-step-title">{html.escape(title)}</h3>{sub}</div></div>',
        unsafe_allow_html=True,
    )


CATEGORY_ICONS = {
    "Who is affected": "👥",
    "What's required or changing": "📋",
    "Deadlines": "⏰",
    "Penalties": "⚖️",
    "Costs and savings": "💰",
}

CHANGE_TONES = {"New": "green", "Changed": "amber", "Removed": "red", "Reinstated": "blue"}


def section_label(section_name: str) -> str:
    """Prefix a section with § unless it already starts with one (avoids "§ § 430.32")."""
    name = section_name.strip()
    return name if name.startswith("§") else f"§ {name}"


STOPWORDS = {
    "the", "a", "an", "and", "or", "of", "to", "in", "for", "on", "by", "with", "as", "is", "are",
    "this", "that", "it", "its", "be", "rule", "from", "at", "such", "including",
}


def _content_words(text: str) -> set:
    return {word for word in re.findall(r"[a-z0-9$]+", text.lower()) if word not in STOPWORDS}


def what_this_means(summary: str, reason: str) -> str:
    """One line for "What this means for you", or "" when it mostly repeats the summary."""
    reason = (reason or "").strip()
    if not reason:
        return ""
    first_sentence = re.split(r"(?<=[.!?])\s+", reason, maxsplit=1)[0]
    words = _content_words(first_sentence)
    if not words:
        return ""
    overlap = len(words & _content_words(summary or "")) / len(words)
    return "" if overlap >= 0.6 else first_sentence


def render_claim_list(title: str, items: list[dict], type_field: str = "", missing_message: str = "Not found in text.") -> None:
    icon = CATEGORY_ICONS.get(title, "•")
    count = f'<span class="rc-count">{len(items)}</span>' if items else ""
    st.markdown(f'<h3 class="rc-cat">{icon} {html.escape(title)} {count}</h3>', unsafe_allow_html=True)

    if not items:
        st.markdown(f'<div class="rc-empty">{html_text(missing_message)}</div>', unsafe_allow_html=True)
        return

    slug = "".join(ch for ch in title.lower() if ch.isalnum())
    for index, item in enumerate(items):
        with st.container(border=True, key=f"rc_card_{slug}_{index}"):
            pills = []
            if type_field and item.get(type_field):
                pills.append(pill(item[type_field], "blue"))
            if title == "What's required or changing" and item.get("change_type") in CHANGE_TONES:
                pills.append(pill(f"Change: {item['change_type']}", CHANGE_TONES[item["change_type"]]))
            if title == "Deadlines" and item.get("change_type") == "Changed":
                pills.append(pill("Change: Changed", "amber"))

            section_name = item.get("section") or "Section not identified"
            if not item.get("section"):
                claim_and_quote = (item.get("claim", "") + " " + item.get("quote", "")).upper()
                if "SUMMARY" in claim_and_quote:
                    section_name = "SUMMARY"
                elif "DATE" in claim_and_quote:
                    section_name = "DATES"
            pills.append(pill(section_label(section_name), "neutral"))
            if item.get("verified"):
                pills.append(pill("✓ Quote verified", "green"))
            else:
                pills.append(pill("⚠ Quote not verified", "red"))
            st.markdown(f'<div class="rc-pills">{"".join(pills)}</div>', unsafe_allow_html=True)

            st.write(escape_dollars(item["claim"]))

            if item.get("old_value") and item.get("old_value") != "Not stated" and item.get("new_value") and item.get("new_value") != "Not stated":
                st.markdown(
                    f'<div class="rc-diff"><span class="rc-old">Old: {html_text(item["old_value"])}</span>'
                    f'<span class="rc-arrow">→</span>'
                    f'<span class="rc-new">New: {html_text(item["new_value"])}</span></div>',
                    unsafe_allow_html=True,
                )
            if item["quote"]:
                quote = escape_dollars(item["quote"])
                st.markdown(f'> "{quote}"')
            if not item.get("verified"):
                st.warning("Warning: this quote could not be verified in the pasted text.")


def build_markdown(result: dict) -> str:
    lines = ["# RuleChange Results", "", "## Summary", result["summary"], ""]

    labels = {"yes": "Likely applies", "no": "Likely does not apply", "unclear": "Unclear"}
    lines.extend([
        "## Industry result",
        labels[result["applies_to_industry"]],
        "",
        result["industry_reason"],
        "",
    ])

    document_labels = {
        "proposed": "Proposed rule",
        "interim_final": "Interim final rule",
        "direct_final": "Direct final rule",
        "final": "Final rule",
        "final_action": "Final action",
        "notice": "Notice (not a rule)",
        "unclear": "Unclear",
    }
    lines.extend(["## Document status", document_labels[result["document_type"]], ""])
    if result["document_type"] == "proposed":
        lines.extend(["This is not final and may change.", ""])

    categories = [
        ("Who is affected", "affected", ""),
        ("What's required or changing", "changes", "obligation_type"),
        ("Deadlines", "deadlines", "deadline_type"),
        ("Penalties", "penalties", ""),
        ("Costs and savings", "costs", "cost_type"),
    ]

    for title, key, type_field in categories:
        lines.extend([f"## {title}", ""])
        items = result[key]
        if not items:
            lines.extend(["Not found in the selected sections.", ""])
            continue

        for item in items:
            label = item.get("obligation_type") or item.get(type_field)
            prefix = f"**{label}** - " if label else ""
            if title == "What's required or changing" and item.get("change_type") in {"New", "Changed", "Removed", "Reinstated"}:
                prefix += f"**Change: {item['change_type']}** - "
            lines.append(f"- {prefix}{item['claim']}")
            if title == "Deadlines" and item.get("change_type") == "Changed":
                lines.append("  - Change: Changed")
            if item.get("old_value") and item.get("old_value") != "Not stated" and item.get("new_value") and item.get("new_value") != "Not stated":
                lines.append(f"  - Old: {item['old_value']}")
                lines.append(f"  - New: {item.get('new_value') or 'Not stated'}")
            lines.append(f"  - Quote: \"{item['quote']}\"" if item["quote"] else "  - Quote: (empty)")
            lines.append(f"  - Section: {item['section'] or 'Section not identified'}")
            status = "Quote verified" if item.get("verified") else "Quote not verified"
            lines.append(f"  - Status: {status}")
            if not item.get("verified"):
                lines.append("  - Warning: this quote could not be verified in the pasted text.")
        lines.append("")

    return "\n".join(lines)


EXAMPLES_DIR = Path(__file__).with_name("examples")
EXAMPLES = [
    ("stove_efficiency", "Stove efficiency rule (Manufacturing)"),
    ("small_business_lending", "Small business lending rule (Community lending)"),
]

# Footer links. Fill these in; each one stays hidden until it has a value.
GITHUB_URL = "https://github.com/JeshwantVana/RuleChange"
LINKEDIN_URL = "https://www.linkedin.com/in/jeshwantvana/"
CONTACT_EMAIL = "jkv15@duke.edu"


@st.cache_resource
def get_limiter() -> DailyLimiter:
    """One limiter for the whole server, shared by every visitor."""
    return DailyLimiter()


def load_example(slug: str) -> dict:
    # Not cached on purpose: st.cache_data would keep serving an old copy
    # after the JSON file changes on a redeploy. The files are tiny.
    return json.loads((EXAMPLES_DIR / f"{slug}.json").read_text())


CUSTOM_INDUSTRY_MAX = 60
INDUSTRY_HELP = "Pick the industry your business is in. This only affects the \"Does it apply to you?\" verdict; the rest comes straight from the rule text."


def resolve_industry(choice: str, custom: str = "") -> str:
    """The industry sent to Gemini: the dropdown choice, or the user's own words for Other.

    Returns "" when nothing usable was chosen.
    """
    if choice == "Select an industry":
        return ""
    if choice == "Other":
        return " ".join(str(custom or "").split())[:CUSTOM_INDUSTRY_MAX]
    return choice


def analysis_cache_key(text: str, industry: str) -> str:
    return hashlib.sha256(f"{industry}\0{text}".encode("utf-8")).hexdigest()


def get_api_key() -> str:
    try:
        return str(st.secrets["GEMINI_API_KEY"]).strip()
    except (KeyError, FileNotFoundError):
        return ""


APP_CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Fraunces:opsz,wght@9..144,600;9..144,700&family=Inter:wght@400;500;600;700&display=swap');

:root {
    --rc-green: #1a8a64;
    --rc-green-dark: #146b4e;
    --rc-mint: #2fbf8a;
    --rc-ink: #14231d;
    --rc-muted: #5f6d66;
    --rc-line: #dbe4de;
    --rc-paper: #f3f6f2;
}

html, body, [class*="css"], .stMarkdown, p, label, input, textarea, button {
    font-family: 'Inter', system-ui, sans-serif;
}

[data-testid="stAppViewContainer"] {
    background:
        radial-gradient(circle at 12% 0%, rgba(127, 224, 181, 0.18), transparent 38%),
        radial-gradient(circle at 92% 8%, rgba(31, 107, 79, 0.10), transparent 32%),
        var(--rc-paper);
}
[data-testid="stHeader"] { background: transparent; }
[data-testid="stMainBlockContainer"] {
    max-width: 1080px;
    padding-top: 2rem;
    padding-bottom: 4rem;
}
h1, h2, h3 { color: var(--rc-ink); letter-spacing: -0.01em; }

/* ---------- Hero ---------- */
.rc-hero {
    position: relative;
    overflow: hidden;
    padding: 40px 40px 34px;
    margin-bottom: 26px;
    border-radius: 20px;
    color: #13372b;
    border: 1px solid #d3e9df;
    background:
        linear-gradient(rgba(26,138,100,0.06) 1px, transparent 1px),
        linear-gradient(90deg, rgba(26,138,100,0.06) 1px, transparent 1px),
        linear-gradient(135deg, #e6f8ef 0%, #e4f3f8 55%, #e9eefc 100%);
    background-size: 28px 28px, 28px 28px, 100% 100%;
    box-shadow: 0 24px 50px -30px rgba(26, 138, 100, 0.45);
    animation: rc-rise 0.6s ease-out both;
}
.rc-hero::after {
    content: "";
    position: absolute;
    right: -80px; top: -80px;
    width: 280px; height: 280px;
    border-radius: 50%;
    background: radial-gradient(circle, rgba(47,191,138,0.30), transparent 70%);
    filter: blur(8px);
}
.rc-eyebrow {
    display: inline-block;
    padding: 5px 12px;
    border-radius: 999px;
    background: rgba(26, 138, 100, 0.10);
    border: 1px solid rgba(26, 138, 100, 0.25);
    color: #137a55;
    font-size: 12px;
    font-weight: 600;
    letter-spacing: 0.08em;
    text-transform: uppercase;
}
.rc-hero h1 {
    margin: 14px 0 8px;
    padding: 0;
    color: #13372b;
    font-family: 'Fraunces', Georgia, serif;
    font-size: clamp(40px, 6vw, 60px);
    line-height: 1;
}
.rc-hero h1 span { color: #1a9a6e; }
.rc-hero p.rc-tagline {
    max-width: 560px;
    margin: 0 0 20px;
    color: #3f554b;
    font-size: 17px;
    line-height: 1.5;
}
.rc-features { display: flex; flex-wrap: wrap; gap: 8px; position: relative; z-index: 1; }
.rc-feature {
    padding: 7px 12px;
    border-radius: 10px;
    background: rgba(255, 255, 255, 0.75);
    border: 1px solid #d3e6dc;
    color: #23392f;
    font-size: 13px;
    font-weight: 500;
    backdrop-filter: blur(4px);
}
.rc-disclaimer {
    margin-top: 18px;
    color: #6b7d74;
    font-size: 12px;
    letter-spacing: 0.04em;
}

/* ---------- Step cards ---------- */
.st-key-rc_source, .st-key-rc_analysis, .st-key-rc_examples {
    background: #ffffff;
    border-radius: 16px !important;
    border-color: var(--rc-line) !important;
    box-shadow: 0 10px 30px -18px rgba(20, 35, 29, 0.35);
    padding: 8px 10px;
    animation: rc-rise 0.5s ease-out both;
}
.rc-step { display: flex; gap: 14px; align-items: center; margin: 4px 0 6px; }
.rc-step-num {
    display: grid; place-items: center;
    width: 40px; height: 40px;
    border-radius: 12px;
    background: linear-gradient(135deg, #2bb07f, #178a63);
    color: #ffffff;
    font-weight: 700;
    font-size: 14px;
    box-shadow: 0 6px 14px -6px rgba(26, 138, 100, 0.55);
}
.rc-step-title { margin: 0 !important; padding: 0 !important; font-size: 20px !important; }
.rc-step-sub { margin: 2px 0 0; color: var(--rc-muted); font-size: 14px; }

/* ---------- Inputs ---------- */
[data-testid="stTextArea"] textarea {
    min-height: 140px;
    border-radius: 12px;
    line-height: 1.6;
    font-size: 15px;
}
[data-testid="stTextInput"] input { border-radius: 10px; }
[data-testid="stButton"] button,
[data-testid="stDownloadButton"] button {
    border-radius: 10px;
    min-height: 44px;
    font-weight: 600;
    transition: transform 120ms ease, box-shadow 120ms ease;
}
[data-testid="stButton"] button:hover,
[data-testid="stDownloadButton"] button:hover { transform: translateY(-1px); }
[data-testid="stButton"] button[kind="primary"] {
    min-height: 52px;
    font-size: 16px;
    border: 0;
    background: linear-gradient(135deg, #2bb07f 0%, #178a63 100%);
    box-shadow: 0 12px 24px -12px rgba(26, 138, 100, 0.6);
}
[data-testid="stButton"] button[kind="primary"]:hover {
    box-shadow: 0 16px 30px -12px rgba(26, 138, 100, 0.7);
}
[data-testid="stExpander"] { border-radius: 12px; background: #ffffff; }
[data-testid="stAlert"] { border-radius: 12px; }

/* ---------- Results ---------- */
.rc-results-head {
    display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 12px;
    margin: 30px 0 14px;
    padding-bottom: 14px;
    border-bottom: 1px solid var(--rc-line);
}
.rc-results-head h2 {
    margin: 0; padding: 0;
    font-family: 'Fraunces', Georgia, serif;
    font-size: 34px;
}
.rc-meta { color: var(--rc-muted); font-size: 13px; overflow-wrap: anywhere; }
.rc-verdict {
    padding: 22px 24px;
    border-radius: 16px;
    border: 1px solid var(--rc-line);
    background: #ffffff;
    box-shadow: 0 10px 30px -18px rgba(20, 35, 29, 0.35);
    margin-bottom: 14px;
}
.rc-verdict.rc-v-green { border-left: 6px solid #1f9d6b; }
.rc-verdict.rc-v-neutral { border-left: 6px solid #9aa7a0; }
.rc-verdict.rc-v-amber { border-left: 6px solid #d98e2b; }
.rc-verdict-label { font-size: 12px; font-weight: 700; letter-spacing: 0.08em; text-transform: uppercase; color: var(--rc-muted); }
.rc-verdict-value { margin: 4px 0 8px; font-family: 'Fraunces', Georgia, serif; font-size: 26px; font-weight: 700; color: var(--rc-ink); }

.rc-stats { display: grid; grid-template-columns: repeat(6, minmax(0, 1fr)); gap: 10px; margin: 6px 0 18px; }
.rc-stat {
    padding: 14px 16px;
    border-radius: 14px;
    background: #ffffff;
    border: 1px solid var(--rc-line);
}
.rc-stat-num { font-size: 26px; font-weight: 700; color: var(--rc-green-dark); line-height: 1.1; }
.rc-stat-label { font-size: 12px; color: var(--rc-muted); font-weight: 500; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }

.rc-cat {
    display: flex; align-items: center; gap: 10px;
    margin: 26px 0 8px !important;
    font-size: 20px !important;
}
.rc-count {
    display: inline-grid; place-items: center;
    min-width: 26px; height: 26px; padding: 0 8px;
    border-radius: 999px;
    background: #e3f3ea;
    color: var(--rc-green-dark);
    font-size: 13px;
    font-weight: 700;
}
.rc-empty {
    padding: 14px 16px;
    border-radius: 12px;
    border: 1px dashed var(--rc-line);
    color: var(--rc-muted);
    font-size: 14px;
    background: rgba(255, 255, 255, 0.6);
}
[class*="st-key-rc_card_"] {
    background: #ffffff;
    border-radius: 14px !important;
    border-color: var(--rc-line) !important;
    transition: box-shadow 150ms ease, transform 150ms ease;
}
[class*="st-key-rc_card_"]:hover {
    box-shadow: 0 14px 30px -18px rgba(20, 35, 29, 0.45);
    transform: translateY(-1px);
}
[class*="st-key-rc_card_"] blockquote {
    margin: 4px 0 0;
    padding: 12px 16px;
    border-left: 3px solid var(--rc-green);
    border-radius: 0 10px 10px 0;
    background: #eef7f1;
    color: #23392f;
    font-family: 'Fraunces', Georgia, serif;
    font-style: italic;
}
[class*="st-key-rc_card_"] blockquote p { margin: 0; }

.rc-pills { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 6px; }
.rc-pill {
    display: inline-block;
    padding: 3px 10px;
    border-radius: 999px;
    font-size: 12px;
    font-weight: 600;
    border: 1px solid transparent;
}
.rc-neutral { background: #f1f4f2; color: #4c5a53; border-color: #e1e7e3; }
.rc-green { background: #e3f6ec; color: #136b47; border-color: #bfe8d3; }
.rc-red { background: #fdecec; color: #a12d2d; border-color: #f6caca; }
.rc-amber { background: #fff3e0; color: #925514; border-color: #f5d7a8; }
.rc-blue { background: #e8f0fd; color: #2350a3; border-color: #c9daf7; }

.rc-diff { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; font-size: 13px; margin-bottom: 8px; }
.rc-old { padding: 4px 10px; border-radius: 8px; background: #fdecec; color: #a12d2d; text-decoration: line-through; }
.rc-new { padding: 4px 10px; border-radius: 8px; background: #e3f6ec; color: #136b47; font-weight: 600; }
.rc-arrow { color: var(--rc-muted); }

[data-testid="stMain"] { scroll-behavior: smooth; }
#rc-source { scroll-margin-top: 80px; }
.rc-jump-row { display: flex; justify-content: center; margin: 18px 0 4px; }
.rc-jump {
    display: inline-block;
    padding: 12px 22px;
    border-radius: 10px;
    background: linear-gradient(135deg, #2bb07f 0%, #178a63 100%);
    color: #ffffff !important;
    font-weight: 600;
    text-decoration: none !important;
    box-shadow: 0 12px 24px -12px rgba(26, 138, 100, 0.6);
    transition: transform 120ms ease;
}
.rc-jump:hover { transform: translateY(-1px); }

.rc-footer {
    display: flex; justify-content: space-between; flex-wrap: wrap; gap: 8px;
    margin-top: 48px;
    padding-top: 18px;
    border-top: 1px solid var(--rc-line);
    color: var(--rc-muted);
    font-size: 13px;
}
.rc-footer a { color: var(--rc-green); font-weight: 600; text-decoration: none; }
.rc-footer a:hover { text-decoration: underline; }

@keyframes rc-rise {
    from { opacity: 0; transform: translateY(10px); }
    to { opacity: 1; transform: translateY(0); }
}

@media (max-width: 900px) {
    .rc-stats { grid-template-columns: repeat(3, minmax(0, 1fr)); }
}
@media (max-width: 640px) {
    .rc-hero { padding: 28px 22px; border-radius: 16px; }
    .rc-results-head h2 { font-size: 28px; }
}
</style>
"""

HOW_IT_WORKS = """
**How it works**

1. Load a rule from the Federal Register, or paste its text. The app keeps the key sections (summary, dates, final action, costs) and, if you choose, the regulatory text.
2. Gemini reads only that text and returns claims about who is affected, what changes, deadlines, penalties, and costs, each with an exact quote.
3. Code, not the AI, checks that every quote appears word for word in the text. Any quote it can't find is marked **Quote not verified**.

**Tested on real rules**

- Tested on 5 unseen Federal Register rules: all 11 effective and compliance dates were correct.
- Quotes are checked by code on every result.

**Known limits**

- It can mislabel the document type (for example, final vs. proposed).
- It explains only the document you give it. It does not check whether a newer version of the rule exists.
- Research tool, not legal advice.
"""

HERO_HTML = """
<div class="rc-hero">
    <span class="rc-eyebrow">Regulation analyzer</span>
    <h1>Rule<span>Change</span></h1>
    <p class="rc-tagline">Understand what a regulation may mean for your business, with every claim tied to the exact source text.</p>
    <div class="rc-features">
        <span class="rc-feature">🔗 Federal Register import</span>
        <span class="rc-feature">✓ Quote-verified claims</span>
        <span class="rc-feature">◎ Industry fit check</span>
        <span class="rc-feature">⬇ Markdown export</span>
    </div>
    <div class="rc-disclaimer">Research tool, not legal advice.</div>
</div>
"""

APPLICABILITY = {
    "yes": ("Likely applies", "green"),
    "no": ("Likely does not apply", "neutral"),
    "unclear": ("Unclear", "amber"),
}

DOCUMENT_STATUS = {
    "proposed": ("Proposed rule", "amber"),
    "interim_final": ("Interim final rule", "blue"),
    "direct_final": ("Direct final rule", "blue"),
    "final": ("Final rule", "green"),
    "final_action": ("Final action", "green"),
    "notice": ("Notice (not a rule)", "neutral"),
}


def main() -> None:
    render_page()
    render_footer()


def render_page() -> None:
    st.set_page_config(page_title="RuleChange: what a regulation means for your business", page_icon="⚖️", layout="wide")
    st.markdown(APP_CSS, unsafe_allow_html=True)
    st.markdown(HERO_HTML, unsafe_allow_html=True)

    example_clicked = None
    with st.container(border=True, key="rc_examples"):
        st.markdown('<h3 class="rc-step-title">Try an example</h3>', unsafe_allow_html=True)
        st.caption("Saved results from real Federal Register rules. No AI call, and nothing counts toward the daily limit.")
        for slug, label in EXAMPLES:
            if st.button(label, key=f"example_{slug}", icon=":material/description:", use_container_width=True):
                example_clicked = slug

    if example_clicked:
        example = load_example(example_clicked)
        st.info(
            f"Sample result: a saved analysis of \"{escape_dollars(example['title'])}\" "
            f"({example['publication_date']}). Gemini was not called."
        )
        render_results(
            copy.deepcopy(example["result"]),
            example["industry"],
            example["source_url"],
            "Not found in the selected sections",
            heading="Sample result",
        )
        st.markdown(
            '<div class="rc-jump-row"><a class="rc-jump" href="#rc-source" target="_self">Analyze your own rule ↓</a></div>',
            unsafe_allow_html=True,
        )
        st.divider()

    if "rule_text" not in st.session_state:
        st.session_state.rule_text = ""
    if "federal_document_type" not in st.session_state:
        st.session_state.federal_document_type = ""
    if "source_label" not in st.session_state:
        st.session_state.source_label = "pasted text"

    with st.container(border=True, key="rc_source"):
        section_heading("01", "Source", "Load a rule from the Federal Register, or paste the text yourself.", anchor="rc-source")
        federal_link = st.text_input("Federal Register link", placeholder="https://www.federalregister.gov/documents/...")
        load_col, clear_col, _ = st.columns([1, 1, 3])
        load_clicked = load_col.button("Load rule", icon=":material/link:", use_container_width=True)
        clear_clicked = clear_col.button("Clear", icon=":material/close:", use_container_width=True)

        if load_clicked:
            try:
                with st.spinner("Loading Federal Register document..."):
                    document = load_federal_register(federal_link)
                cleaned_full_text = clean_regulation_text(document["full_text"])
                st.session_state.full_rule_text = cleaned_full_text
                key_report = selection_report(cleaned_full_text, "Key sections + regulatory text")
                st.session_state.rule_text = key_report["selected_text"]
                st.session_state.selected_rule_text = key_report["selected_text"]
                st.session_state.federal_document_type = document["document_type"]
                st.session_state.federal_title = document["title"]
                st.session_state.federal_publication_date = document["publication_date"]
                st.session_state.source_label = federal_link.strip()
                st.success(f"Loaded: {document['title']}")
            except FederalRegisterError as error:
                st.error(str(error))

        if clear_clicked:
            st.session_state.rule_text = ""
            st.session_state.selected_rule_text = ""
            st.session_state.full_rule_text = ""
            st.session_state.source_label = "pasted text"
            st.session_state.federal_document_type = ""
            st.session_state.federal_title = ""
            st.session_state.federal_publication_date = ""
            st.rerun()

        if st.session_state.get("federal_title"):
            st.caption(f"Title: {st.session_state.federal_title}")
            if st.session_state.get("federal_publication_date"):
                st.caption(f"Publication date: {st.session_state.federal_publication_date}")

        def mark_pasted_text():
            if st.session_state.rule_text:
                st.session_state.source_label = "pasted text"
                st.session_state.full_rule_text = ""
                st.session_state.federal_document_type = ""

        regulation_text = st.text_area(
            "Paste regulation text",
            key="rule_text",
            height=140,
            placeholder="Paste the regulation here...",
            on_change=mark_pasted_text,
        )

        main_sections = top_level_sections(regulation_text) if regulation_text else []
        if main_sections:
            section_mode = st.radio(
                "What sections should be analyzed?",
                ["Key sections", "Key sections + regulatory text", "Choose my own"],
                horizontal=True,
            )

            own_names = []
            if section_mode == "Choose my own":
                with st.expander("Choose main sections", expanded=False):
                    for index, (heading, content) in enumerate(main_sections):
                        if st.checkbox(heading, value=False, key=f"top_section_{index}"):
                            own_names.append(heading)

            report = selection_report(regulation_text, section_mode, own_names)
            selected_text = report["selected_text"]
            st.session_state.selected_rule_text = selected_text

            estimated_tokens = report["estimated_tokens"]
            st.caption(
                f"Included: {', '.join(report['included']) or 'none'}. "
                f"Left out: {', '.join(report['omitted']) or 'none'}. "
                f"Characters: {report['character_count']:,}. Estimated: about {estimated_tokens:,} tokens."
            )

            if len(selected_text) > MAX_TEXT_LENGTH:
                st.warning(f"The selected sections are too long ({len(selected_text):,} characters). Choose fewer sections before clicking Analyze rule.")
        else:
            st.session_state.selected_rule_text = regulation_text

    with st.expander("How it works / Tested on real rules", expanded=False):
        st.markdown(HOW_IT_WORKS)

    with st.container(border=True, key="rc_analysis"):
        section_heading("02", "Analysis", "Pick your industry and get a source-linked breakdown.")
        if "selected_industry" not in st.session_state:
            st.session_state.selected_industry = "Select an industry"
        industry_choice = st.selectbox("Industry", INDUSTRIES, key="selected_industry", help=INDUSTRY_HELP)
        custom_industry = ""
        if industry_choice == "Other":
            custom_industry = st.text_input(
                "Describe your business",
                key="custom_industry",
                max_chars=CUSTOM_INDUSTRY_MAX,
                placeholder="e.g. oil and gas exploration",
            )
        industry = resolve_industry(industry_choice, custom_industry)

        current_analysis_text = st.session_state.get("selected_rule_text", regulation_text)
        old_result_fingerprint = st.session_state.get("result_fingerprint")
        if old_result_fingerprint is not None:
            old_text, old_industry = old_result_fingerprint
            if old_text != current_analysis_text or old_industry != industry:
                st.warning("Out of date: the rule text or industry changed since this result was generated.")

        analyze_clicked = st.button("Analyze rule", type="primary", icon=":material/bolt:", use_container_width=True)

        limiter = get_limiter()
        st.caption(f"{limiter.remaining()} of {limiter.limit} free analyses left today (resets at midnight Pacific).")

    if not analyze_clicked:
        return

    if industry_choice == "Select an industry":
        st.error("Select an industry before analyzing.")
        return
    if not industry:
        st.error("Describe your business in a few words, or pick an industry from the list.")
        return
    if not regulation_text.strip():
        st.error(escape_dollars("Enter regulation text before analyzing."))
        return
    if is_link_or_title_only(regulation_text):
        st.error("Paste the rule's full text, or use the link box above.")
        return
    if len(st.session_state.get("selected_rule_text", regulation_text)) > MAX_TEXT_LENGTH:
        st.error("The selected sections are too long. Choose fewer sections before analyzing.")
        return

    analysis_text = st.session_state.get("selected_rule_text", regulation_text)
    if not analysis_text:
        st.error("Select at least one section to analyze.")
        return

    # Same text + industry already analyzed in this session: reuse it, don't call Gemini.
    cache = st.session_state.setdefault("analysis_cache", {})
    cache_key = analysis_cache_key(analysis_text, industry)
    if cache_key in cache:
        result = copy.deepcopy(cache[cache_key])
        st.caption("Showing your earlier result for this text and industry. Gemini was not called again.")
    else:
        if limiter.remaining() == 0:
            st.warning(LIMIT_MESSAGE)
            return

        api_key = get_api_key()
        if not api_key:
            st.error(escape_dollars("Missing API key. Add GEMINI_API_KEY to Streamlit secrets."))
            return

        def count_gemini_call() -> None:
            if not limiter.try_use():
                raise AnalysisError(LIMIT_MESSAGE)

        try:
            with st.spinner("Processing rule..."):
                busy_status = st.empty()
                busy_status.info("Processing the rule...")
                result = analyze_rule(
                    analysis_text,
                    industry,
                    api_key,
                    st.session_state.get("federal_document_type", ""),
                    status_callback=lambda message: busy_status.info(message),
                    before_request=count_gemini_call,
                )
            busy_status.empty()
        except AnalysisError as error:
            if str(error) == LIMIT_MESSAGE:
                st.warning(LIMIT_MESSAGE)
            else:
                st.error(escape_dollars(str(error)))
            return
        cache[cache_key] = copy.deepcopy(result)

    st.session_state.result_fingerprint = (analysis_text, industry)
    result = verify_claim_quotes(analysis_text, result)

    federal_document_type = st.session_state.get("federal_document_type", "")
    if federal_document_type in DOCUMENT_STATUS:
        result["document_type"] = federal_document_type
    elif not federal_document_type:
        result["document_type"] = "unclear"

    missing_message = "Not found in the selected sections" if main_sections else "Not found in text"
    render_results(result, industry, st.session_state.get("source_label", "pasted text"), missing_message)


def render_footer() -> None:
    links = [
        f'<a href="{html.escape(GITHUB_URL)}" target="_blank">GitHub</a>',
        f'<a href="{html.escape(LINKEDIN_URL)}" target="_blank">LinkedIn</a>',
        f'<a href="mailto:{html.escape(CONTACT_EMAIL)}">Email</a>',
    ]
    st.markdown(
        '<div class="rc-footer"><span>Built by Jeshwant (Jesh) Vana, Duke University</span>'
        f'<span class="rc-footer-links">{" · ".join(links)}</span></div>',
        unsafe_allow_html=True,
    )


def render_results(result: dict, industry: str, source_label: str, missing_message: str, heading: str = "Results") -> None:
    st.markdown(
        f'<div class="rc-results-head"><h2>{html.escape(heading)}</h2>'
        f'<div class="rc-meta">Industry: <b>{html.escape(industry)}</b> · Source: {html_text(source_label)}</div></div>',
        unsafe_allow_html=True,
    )

    # Verdict card: applicability + document status + summary
    applies_label, applies_tone = APPLICABILITY.get(result["applies_to_industry"], APPLICABILITY["unclear"])
    status_label, status_tone = DOCUMENT_STATUS.get(result["document_type"], ("Document status: Unclear", "neutral"))
    summary = result["summary"] if result["is_regulation"] else "This does not appear to be a regulation."
    reason = result.get("industry_reason", "").strip()
    st.markdown(
        f'<div class="rc-verdict rc-v-{applies_tone}">'
        f'<div class="rc-verdict-label">For {html.escape(industry)}</div>'
        f'<div class="rc-verdict-value">{applies_label}</div>'
        f'<div class="rc-pills">{pill(status_label, status_tone)}</div>'
        f'</div>',
        unsafe_allow_html=True,
    )
    if result["document_type"] == "proposed":
        st.warning("This is not final and may change.")

    st.markdown("#### Summary")
    st.write(escape_dollars(summary))
    meaning = what_this_means(summary, reason)
    if meaning:
        st.markdown(f"**What this means for you:** {escape_dollars(meaning)}")

    categories = [
        ("Who is affected", "affected", ""),
        ("What's required or changing", "changes", "obligation_type"),
        ("Deadlines", "deadlines", "deadline_type"),
        ("Penalties", "penalties", ""),
        ("Costs and savings", "costs", "cost_type"),
    ]
    all_items = [item for _, key, _ in categories for item in result[key]]
    verified = sum(1 for item in all_items if item.get("verified"))
    short_labels = {"affected": "Affected", "changes": "Changes", "deadlines": "Deadlines", "penalties": "Penalties", "costs": "Costs"}
    stats = "".join(
        f'<div class="rc-stat"><div class="rc-stat-num">{len(result[key])}</div>'
        f'<div class="rc-stat-label">{CATEGORY_ICONS[title]} {short_labels[key]}</div></div>'
        for title, key, _ in categories
    )
    stats += (
        f'<div class="rc-stat"><div class="rc-stat-num">{verified}/{len(all_items)}</div>'
        f'<div class="rc-stat-label">✓ Verified</div></div>'
    )
    st.markdown(f'<div class="rc-stats">{stats}</div>', unsafe_allow_html=True)

    for title, key, type_field in categories:
        render_claim_list(title, result[key], type_field, missing_message)

    st.write("")
    st.download_button(
        "Download results",
        data=build_markdown(result),
        file_name="rulechange-sample.md" if heading == "Sample result" else "rulechange-results.md",
        mime="text/markdown",
        icon=":material/download:",
        use_container_width=True,
    )


if __name__ == "__main__":
    main()
