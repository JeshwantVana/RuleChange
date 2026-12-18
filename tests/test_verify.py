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


def test_made_up_quote_fails():
    source = "Restaurants must post allergen notices."
    assert not quote_is_verified(source, "Restaurants must submit a $10,000 fee.")


def test_empty_quote_fails():
    source = "This is the source text."
    assert not quote_is_verified(source, "")
