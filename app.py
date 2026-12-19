import streamlit as st

from analyze import AnalysisError, MAX_TEXT_LENGTH, analyze_rule
from federal_register import FederalRegisterError, load_federal_register
from text_cleanup import clean_regulation_text, split_rule_sections, top_level_sections, choose_sections, estimate_tokens, selection_report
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


def render_claim_list(title: str, items: list[dict], type_field: str = "", missing_message: str = "Not found in text.") -> None:
    st.subheader(title)

    if not items:
        st.write(escape_dollars(missing_message))
        return

    for item in items:
        if type_field and item.get(type_field):
            st.caption(f"{item[type_field]}")
        if title == "What's required or changing" and item.get("change_type"):
            st.caption(f"Change: {item['change_type']}")
        st.write(escape_dollars(item["claim"]))
        if item["quote"]:
            quote = escape_dollars(item["quote"])
            st.markdown(f'> "{quote}"')
        section_name = item.get("section") or "Section not identified"
        if not item.get("section"):
            claim_and_quote = (item.get("claim", "") + " " + item.get("quote", "")).upper()
            if "SUMMARY" in claim_and_quote:
                section_name = "SUMMARY"
            elif "DATE" in claim_and_quote:
                section_name = "DATES"
        section = escape_dollars(section_name)
        st.caption(f"Section: {section}")
        badge = "Quote verified" if item.get("verified") else "Quote not verified"
        st.caption(badge)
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

    document_labels = {"proposed": "Proposed rule", "final": "Final rule", "unclear": "Unclear"}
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
            if title == "What's required or changing" and item.get("change_type"):
                prefix += f"**Change: {item['change_type']}** - "
            lines.append(f"- {prefix}{item['claim']}")
            lines.append(f"  - Quote: \"{item['quote']}\"" if item["quote"] else "  - Quote: (empty)")
            lines.append(f"  - Section: {item['section'] or 'Section not identified'}")
            status = "Quote verified" if item.get("verified") else "Quote not verified"
            lines.append(f"  - Status: {status}")
            if not item.get("verified"):
                lines.append("  - Warning: this quote could not be verified in the pasted text.")
        lines.append("")

    return "\n".join(lines)


def get_api_key() -> str:
    try:
        return str(st.secrets["GEMINI_API_KEY"]).strip()
    except (KeyError, FileNotFoundError):
        return ""


def main() -> None:
    st.set_page_config(page_title="RuleChange", page_icon="R", layout="centered")

    st.title("RuleChange")
    st.write(escape_dollars("Understand what a regulation may mean for your business, with claims tied to exact text."))
    st.caption("Research tool, not legal advice.")
    st.caption("Model: gemini-3.5-flash-lite")

    if "rule_text" not in st.session_state:
        st.session_state.rule_text = ""
    if "federal_document_type" not in st.session_state:
        st.session_state.federal_document_type = ""

    federal_link = st.text_input("Federal Register link", placeholder="https://www.federalregister.gov/documents/...")
    if st.button("Load rule"):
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
            st.success(f"Loaded: {document['title']}")
        except FederalRegisterError as error:
            st.error(str(error))

    if st.session_state.get("federal_title"):
        st.caption(f"Title: {st.session_state.federal_title}")
        if st.session_state.get("federal_publication_date"):
            st.caption(f"Publication date: {st.session_state.federal_publication_date}")

    regulation_text = st.text_area(
        "Paste regulation text",
        key="rule_text",
        height=280,
        placeholder="Paste the regulation here...",
    )

    main_sections = top_level_sections(regulation_text) if regulation_text else []
    if main_sections:
        section_mode = st.radio(
            "What should Gemini analyze?",
            ["Key sections", "Key sections + regulatory text", "Choose my own"],
            horizontal=False,
        )

        own_names = []
        if section_mode == "Choose my own":
            with st.expander("Choose main sections", expanded=False):
                for index, (heading, content) in enumerate(main_sections):
                    if st.checkbox(heading, value=False, key=f"top_section_{index}"):
                        own_names.append(heading)

        report = selection_report(regulation_text, section_mode, own_names)
        chosen = report["chosen"]
        selected_text = report["selected_text"]
        st.session_state.selected_rule_text = selected_text

        if section_mode == "Key sections":
            included = "Summary, dates, final action/amendments, and costs/savings"
        elif section_mode == "Key sections + regulatory text":
            included = "Summary, dates, final action/amendments, costs/savings, and regulatory text"
        else:
            included = "your selected main sections"

        estimated_tokens = report["estimated_tokens"]
        st.caption(
            f"Included: {', '.join(report['included']) or 'none'}. "
            f"Left out: {', '.join(report['omitted']) or 'none'}. "
            f"Characters: {report['character_count']:,}. Estimated: about {estimated_tokens:,} tokens."
        )

        if len(selected_text) > MAX_TEXT_LENGTH:
            st.warning(f"The selected sections are too long ({len(selected_text):,} characters). Choose fewer sections before clicking Analyze rule.")

    if main_sections:
        pass
    else:
        st.session_state.selected_rule_text = regulation_text

    if "selected_industry" not in st.session_state:
        st.session_state.selected_industry = "Select an industry"
    industry = st.selectbox("Industry", INDUSTRIES, key="selected_industry")

    current_analysis_text = st.session_state.get("selected_rule_text", regulation_text)
    old_result_fingerprint = st.session_state.get("result_fingerprint")
    if old_result_fingerprint is not None:
        old_text, old_industry = old_result_fingerprint
        if old_text != current_analysis_text or old_industry != industry:
            st.warning("Out of date: the rule text or industry changed since this result was generated.")

    if st.button("Analyze rule", type="primary", use_container_width=True):
        if industry == "Select an industry":
            st.error("Select an industry before analyzing.")
        elif not regulation_text.strip():
            st.error(escape_dollars("Enter regulation text before analyzing."))
        elif is_link_or_title_only(regulation_text):
            st.error("Paste the rule's full text, or use the link box above.")
        elif len(st.session_state.get("selected_rule_text", regulation_text)) > MAX_TEXT_LENGTH:
            st.error("The selected sections are too long. Choose fewer sections before analyzing.")
        else:
            api_key = get_api_key()
            if not api_key:
                st.error(escape_dollars("Missing Gemini API key. Add GEMINI_API_KEY to Streamlit secrets."))
            else:
                try:
                    with st.spinner("Analyzing rule..."):
                        analysis_text = st.session_state.get("selected_rule_text", regulation_text)
                        if not analysis_text:
                            st.error("Select at least one section to analyze.")
                            st.stop()

                        busy_status = st.empty()
                        result = analyze_rule(
                            analysis_text,
                            industry,
                            api_key,
                            st.session_state.get("federal_document_type", ""),
                            status_callback=lambda message: busy_status.info(message),
                        )

                    st.markdown("## Summary")
                    st.session_state.result_fingerprint = (analysis_text, industry)
                    st.caption(f"Industry: {industry}")
                    st.caption(f"Model: {result.get('_model_used', 'gemini-3.5-flash-lite')}")
                    if not result["is_regulation"]:
                        st.write(escape_dollars("This does not appear to be a regulation."))
                    else:
                        st.write(escape_dollars(result["summary"]))

                    result = verify_claim_quotes(analysis_text, result)

                    applicability = result["applies_to_industry"]
                    if applicability == "yes":
                        st.caption("Likely applies")
                    elif applicability == "no":
                        st.caption("Likely does not apply")
                    else:
                        st.caption("Unclear")

                    reason = result.get("industry_reason", "").strip()
                    if reason:
                        st.write(escape_dollars(reason))

                    federal_document_type = st.session_state.get("federal_document_type", "")
                    if federal_document_type in {"proposed", "final"}:
                        result["document_type"] = federal_document_type
                    elif not federal_document_type:
                        result["document_type"] = "unclear"

                    document_type = result["document_type"]
                    if document_type == "proposed":
                        st.info("Proposed rule")
                        st.warning("This is not final and may change.")
                    elif document_type == "final":
                        st.info("Final rule")
                    else:
                        st.info("Document status: Unclear")

                    missing_message = "Not found in the selected sections" if main_sections else "Not found in text."
                    render_claim_list("Who is affected", result["affected"], missing_message=missing_message)
                    render_claim_list("What's required or changing", result["changes"], "obligation_type", missing_message)
                    render_claim_list("Deadlines", result["deadlines"], "deadline_type", missing_message)
                    render_claim_list("Penalties", result["penalties"], missing_message=missing_message)
                    render_claim_list("Costs and savings", result["costs"], "cost_type", missing_message)

                    st.download_button(
                        "Download results",
                        data=build_markdown(result),
                        file_name="rulechange-results.md",
                        mime="text/markdown",
                        use_container_width=True,
                    )
                except AnalysisError as error:
                    st.error(escape_dollars(str(error)))


if __name__ == "__main__":
    main()
