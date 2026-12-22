from verify import quote_is_verified


def test_exact_quote():
    source = "Utilities must pay a fee of $4,000 annually."
    assert quote_is_verified(source, "Utilities must pay a fee of $4,000 annually.")


def test_extra_spaces_are_ignored():
    source = "The   filing   fee is $4,000."
    assert quote_is_verified(source, "The filing fee is $4,000.")


def test_curly_quotes_are_ignored():
    source = 'The notice says “Reports are optional.”'
    assert quote_is_verified(source, 'The notice says "Reports are optional."')


def test_changed_number_fails():
    source = "Under $50 million in assets, with costs of $4,000."
    assert not quote_is_verified(source, "Under $50 million in assets, with costs of $5,000")


def test_penalty_exact_quote_is_verified():
    from verify import verify_claim_quotes

    source = "Section IV.D. Violators are subject to a $10,000 civil penalty."
    result = {"penalties": [{"claim": "The civil penalty is $10,000.", "quote": "a $10,000 civil penalty", "section": "IV.D."}], "affected": [], "changes": [], "deadlines": [], "costs": []}

    verified = verify_claim_quotes(source, result)

    assert verified["penalties"][0]["verified"] is True


def test_quote_does_not_join_passages():
    source = "The filing begins July 1, 2027. The grace period ends October 1, 2027."
    assert not quote_is_verified(source, "The filing begins July 1, 2027. ... The grace period ends October 1, 2027.")


def test_08494_quote_missing_considered_is_not_verified():
    source = "This rule is considered an Executive Order 14192 deregulatory action."
    quote = "This rule is an Executive Order 14192 deregulatory action"
    assert not quote_is_verified(source, quote)
    assert quote_is_verified(source, "This rule is considered an Executive Order 14192 deregulatory action")


def test_made_up_quote_fails():
    source = "Restaurants must post allergen notices."
    assert not quote_is_verified(source, "Restaurants must submit a $10,000 fee.")


def test_empty_quote_fails():
    source = "This is the source text."
    assert not quote_is_verified(source, "")
