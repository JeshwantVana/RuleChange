from unittest.mock import patch

from federal_register import load_federal_register


def test_document_2026_25249_saved_mock():
    document_response = type("Response", (), {
        "status_code": 200,
        "ok": True,
        "headers": {"Content-Type": "application/json"},
        "text": "",
        "json": lambda self: {
            "title": "Saved Rule 2026-25249",
            "type": "Final Rule",
            "publication_date": "2026-11-20",
            "raw_text_url": "https://www.federalregister.gov/documents/2026-25249.txt",
        },
    })()

    text_response = type("Response", (), {
        "status_code": 200,
        "ok": True,
        "headers": {"Content-Type": "text/html"},
        "text": """
        <html><body>
          <script>ignored()</script>
          <h1>SUMMARY</h1><p>The agency finalizes reporting requirements &amp; savings.</p>
          [[Page 12345]]
          <h1>DATES</h1><p>The effective date is January 1, 2027.</p>
          <h1>AMENDMENTS</h1><p>Section 12(b) is removed.</p>
          <h1>For the reasons stated in the preamble</h1><p>The agency adopts the rule.</p>
        </body></html>
        """,
    })()

    with patch("federal_register.requests.get", side_effect=[document_response, text_response]):
        result = load_federal_register("https://www.federalregister.gov/d/2026-25249")

    assert result["document_number"] == "2026-25249"
    assert result["document_type"] == "final"
    assert "<script" not in result["full_text"]
    assert "[[Page 12345]]" not in result["full_text"]
    assert "savings" in result["full_text"]
