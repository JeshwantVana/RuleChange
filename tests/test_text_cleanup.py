from federal_register import clean_html
from text_cleanup import clean_regulation_text, split_rule_sections, default_selected_sections, find_inline_section


def test_clean_html_removes_tags_scripts_entities_and_page_markers():
    raw = """
    <html><body>
      <script>alert('bad')</script>
      <h1>SUMMARY</h1>
      <p>The rule costs &amp; saves $4,000.<br>It applies [email&#160;protected]</p>
      [[Page 12345]]
      ==============================
      <p>He said ``optional'' reporting.</p>
    </body></html>
    """

    text = clean_html(raw)

    assert "<" not in text
    assert "script" not in text.lower()
    assert "&amp;" not in text
    assert "[[Page 12345]]" not in text
    assert "=====" not in text
    assert "[email" not in text
    assert 'He said "optional" reporting.' in text


def test_wrapped_lines_join_but_paragraphs_remain():
    text = "This sentence is wrapped\nacross two lines and stays together.\n\nDATES\nThe date is July 1, 2027."
    cleaned = clean_regulation_text(text)

    assert "wrapped across two lines" in cleaned
    assert "\n\nDATES\n" in cleaned


def test_footnotes_move_out_of_main_text():
    text = "The rule requires filing.\n\nFootnotes\n1 The estimate is preliminary."
    cleaned = clean_regulation_text(text)

    assert cleaned.endswith("FOOTNOTES\nFootnotes\n1 The estimate is preliminary.")


def test_inline_section_name_is_preserved():
    assert find_inline_section("Amend Section 12.4(b) by changing the standard.") == "Section 12.4(b)"


def test_default_sections_for_saved_sample_shape():
    text = """SUMMARY
The rule updates reporting.

DATES
The effective date is July 1, 2027.

AMENDMENTS
Section 12(b) is removed.

COSTS AND SAVINGS
The rule avoids $50,000 in costs.

For the reasons stated in the preamble
The agency adopts this final action.

CONTACT
Call the agency.

TABLE OF CONTENTS
Other procedural text.
"""
    sections = split_rule_sections(text)
    selected = default_selected_sections(sections)

    assert "SUMMARY" in selected
    assert "DATES" in selected
    assert "AMENDMENTS" in selected
    assert "COSTS AND SAVINGS" in selected
    assert "For the reasons stated in the preamble" in selected
    assert "CONTACT" not in selected
    assert "TABLE OF CONTENTS" not in selected
