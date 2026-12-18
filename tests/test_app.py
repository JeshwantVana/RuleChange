from app import escape_dollars


def test_escape_dollars_preserves_text_and_escapes_both_signs():
    text = "under $50 million in assets, with costs of $4,000"

    escaped = escape_dollars(text)

    assert escaped == r"under \$50 million in assets, with costs of \$4,000"
    assert text == "under $50 million in assets, with costs of $4,000"
