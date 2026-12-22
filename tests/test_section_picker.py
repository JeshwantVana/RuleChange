from text_cleanup import choose_sections, estimate_tokens, top_level_sections, selection_report


STOVE_RULE = """I. Summary
The Consumer Safety Commission finalizes stove safety requirements.
A. Scope
This section applies to residential cooking appliances.

II. Dates
The rule is effective January 1, 2027.

III. Costs and Savings
Manufacturers may save $120 million in compliance costs.

IV. Amendments
Section 12(b) is removed.

V. For the reasons stated in the preamble
The agency adopts the following final regulatory text.

TABLE OF CONTENTS
Procedural index.

FOR FURTHER INFORMATION CONTACT
Call 202-555-0100.

FOOTNOTES
1. The estimate is preliminary.

SIGNATURE
Signed by the agency director.
"""


def test_saved_stove_rule_includes_dates_and_ivb_cost_paragraph():
    stove_text = "DATES\nEffective January 1, 2027.\n\nIV.B. Economic Impact\nThe rule avoids $120 million in costs."
    chosen, selected_text = choose_sections(stove_text, "Key sections")

    assert "DATES" in selected_text
    assert "IV.B." in selected_text
    assert "$120 million" in selected_text


def test_saved_stove_rule_has_only_main_headings():
    sections = top_level_sections(STOVE_RULE)
    names = [heading for heading, _ in sections]

    assert any("I. Summary" in name for name in names)
    assert any("II. Dates" in name for name in names)
    assert not any("A. Scope" in name for name in names)
    assert not any("TABLE OF CONTENTS" in name.upper() for name in names)
    assert not any("CONTACT" in name.upper() for name in names)


def test_key_sections_excludes_contacts_and_selects_stove_key_sections():
    chosen, text = choose_sections(STOVE_RULE, "Key sections")
    names = "\n".join(name for name, _ in chosen)

    assert "I. Summary" in names
    assert "II. Dates" in names
    assert "III. Costs and Savings" in names
    assert "IV. Amendments" in names
    assert "CONTACT" not in names.upper()
    assert "TABLE OF CONTENTS" not in names.upper()


def test_key_sections_plus_text_includes_final_preamble():
    chosen, text = choose_sections(STOVE_RULE, "Key sections + regulatory text")
    names = "\n".join(name for name, _ in chosen)

    assert "V. For the reasons stated in the preamble" in names
    assert "final regulatory text" in text


def test_own_choice_uses_selected_main_section_only():
    chosen, text = choose_sections(STOVE_RULE, "Choose my own", ["II. Dates"])

    assert len(chosen) == 1
    assert "January 1, 2027" in text
    assert "$120 million" not in text


def test_short_pasted_text_has_no_section_picker():
    assert top_level_sections("Section 1. Restaurants must post a notice.") == []


def test_document_2026_08494_mock_stays_under_limit():
    text = "I. SUMMARY\n" + ("Important summary. " * 1000) + "\n\nII. DATES\nEffective January 1, 2027.\n\nIII. FINAL ACTION\n" + ("Amendment text. " * 5000) + "\n\nIV.B. ECONOMIC IMPACT\n" + ("The estimated annual total cost is $10 million. " * 3000) + "\n\nV. OTHER\n" + ("Procedural detail. " * 10000)
    report = selection_report(text, "Key sections")

    assert report["character_count"] <= 150_000
    assert any("SUMMARY" in name.upper() for name in report["included"])
    assert any("DATES" in name.upper() for name in report["included"])


def test_preamble_dates_and_embedded_final_summary_are_selected_first():
    text = (
        "SUMMARY: The Bureau revises thresholds.\n\n"
        "DATES: This final rule is effective on June 30, 2026. The compliance date is January 1, 2028.\n\n"
        "FOR FURTHER INFORMATION CONTACT: Contact details.\n\n"
        "SUPPLEMENTARY INFORMATION:\n\n"
        "III. Discussion of the Final Rule\n\n"
        "A. Summary of the Final Rule\nThe biggest change raises a threshold from $5 million to $10 million.\n\n"
        "B. Detailed Discussion\nMore detailed discussion.\n\n"
        "V. Grace Period Policy Statement\nA grace period applies through December 31, 2027."
    )
    report = selection_report(text, "Key sections")
    chosen_text = report["selected_text"]

    assert chosen_text.index("SUMMARY:") < chosen_text.index("DATES:")
    assert "effective on June 30, 2026" in chosen_text
    assert "January 1, 2028" in chosen_text
    assert "A. Summary of the Final Rule" in chosen_text
    assert "Grace Period" in chosen_text
    assert report["character_count"] <= 150_000


def test_link_load_uses_key_sections_plus_regulatory_text():
    text = STOVE_RULE
    report = selection_report(text, "Key sections + regulatory text")

    assert report["character_count"] <= 150_000
    assert any("SUMMARY" in name.upper() for name in report["included"])
    assert any("DATES" in name.upper() for name in report["included"])


def test_document_2026_25249_mock_report():
    report = selection_report(STOVE_RULE, "Key sections")

    assert report["character_count"] <= 150_000
    assert any("SUMMARY" in name.upper() for name in report["included"])
    assert any("DATES" in name.upper() for name in report["included"])


def test_long_sample_limits_main_headings_and_estimates_tokens():
    text = "I. Part I\nText.\n" + "".join([f"A. Subheading {index}\nMore detail.\n" for index in range(1, 31)])
    sections = top_level_sections(text)

    assert len(sections) == 1
    assert not any("A. Subheading" in heading for heading, _ in sections)
    assert estimate_tokens(text) > 100
