from app import analysis_cache_key


def test_cache_key_depends_on_text_and_industry():
    assert analysis_cache_key("Rule text", "Energy") == analysis_cache_key("Rule text", "Energy")
    assert analysis_cache_key("Rule text", "Energy") != analysis_cache_key("Rule text", "Healthcare")
    assert analysis_cache_key("Rule text", "Energy") != analysis_cache_key("Other text", "Energy")
