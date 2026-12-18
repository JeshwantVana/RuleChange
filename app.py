import streamlit as st

from analyze import AnalysisError, MAX_TEXT_LENGTH, analyze_rule
from verify import verify_claim_quotes


def escape_dollars(text: str) -> str:
    """Escape dollar signs only for Streamlit display, not stored data."""
    return text.replace("$", r"\$")


INDUSTRIES = [
    "Community lending",
    "Energy",
    "Healthcare",
    "Restaurants",
    "Technology",
    "Other",
]


def render_claim_list(title: str, items: list[dict]) -> None:
    st.subheader(title)

    if not items:
        st.write(escape_dollars("Not found in text."))
        return

    for item in items:
        st.write(escape_dollars(item["claim"]))
        if item["quote"]:
            quote = escape_dollars(item["quote"])
            st.markdown(f'> "{quote}"')
        section = escape_dollars(item["section"] or "Section not identified")
        st.caption(f"Section: {section}")
        badge = "Quote verified" if item.get("verified") else "Quote not verified"
        st.caption(badge)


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

    regulation_text = st.text_area(
        "Paste regulation text",
        height=280,
        placeholder="Paste the regulation here...",
    )
    industry = st.selectbox("Industry", INDUSTRIES)

    if st.button("Analyze rule", type="primary", use_container_width=True):
        if not regulation_text.strip():
            st.error(escape_dollars("Enter regulation text before analyzing."))
        elif len(regulation_text) > MAX_TEXT_LENGTH:
            st.error(escape_dollars("The regulation text is too long. Please use 50,000 characters or fewer."))
        else:
            api_key = get_api_key()
            if not api_key:
                st.error(escape_dollars("Missing Gemini API key. Add GEMINI_API_KEY to Streamlit secrets."))
            else:
                try:
                    with st.spinner("Analyzing rule..."):
                        result = analyze_rule(regulation_text, industry, api_key)

                    st.markdown("## Summary")
                    if not result["is_regulation"]:
                        st.write(escape_dollars("This does not appear to be a regulation."))
                    else:
                        st.write(escape_dollars(result["summary"]))

                    result = verify_claim_quotes(regulation_text, result)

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

                    render_claim_list("Who is affected", result["affected"])
                    render_claim_list("What changes", result["changes"])
                    render_claim_list("Deadlines", result["deadlines"])
                    render_claim_list("Likely costs", result["costs"])
                except AnalysisError as error:
                    st.error(escape_dollars(str(error)))


if __name__ == "__main__":
    main()
