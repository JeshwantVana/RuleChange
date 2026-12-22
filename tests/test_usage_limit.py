import json
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

import pytest

import analyze
from app import analysis_cache_key
from usage_limit import LIMIT_MESSAGE, PACIFIC, DailyLimiter, pacific_today
from verify import verify_claim_quotes
from tests.test_analyze import VALID_RESULT, gemini_response


def test_limiter_allows_15_calls_then_stops():
    limiter = DailyLimiter(15)
    now = datetime(2027, 1, 5, 10, 0, tzinfo=PACIFIC)
    assert all(limiter.try_use(now) for _ in range(15))
    assert limiter.try_use(now) is False
    assert limiter.remaining(now) == 0


def test_limiter_resets_at_midnight_pacific():
    limiter = DailyLimiter(1)
    assert limiter.try_use(datetime(2027, 1, 5, 23, 59, tzinfo=PACIFIC))
    assert limiter.try_use(datetime(2027, 1, 5, 23, 59, 30, tzinfo=PACIFIC)) is False
    assert limiter.try_use(datetime(2027, 1, 6, 0, 0, 1, tzinfo=PACIFIC))


def test_pacific_day_not_utc_day():
    # 7:00 UTC on Jan 6 is still Jan 5 in California.
    utc_morning = datetime.fromisoformat("2027-01-06T07:00:00+00:00")
    assert str(pacific_today(utc_morning)) == "2027-01-05"


def test_before_request_runs_before_each_gemini_call():
    calls = []
    with patch.object(analyze.genai, "Client") as client_class:
        client_class.return_value.models.generate_content.return_value = gemini_response(VALID_RESULT)
        analyze.analyze_rule("Sec. 1. Test text.", "Other", "test-key", before_request=lambda: calls.append(1))
    assert calls == [1]


def test_limit_error_stops_before_gemini_and_keeps_message():
    def blocked():
        raise analyze.AnalysisError(LIMIT_MESSAGE)

    with patch.object(analyze.genai, "Client") as client_class:
        with pytest.raises(analyze.AnalysisError, match="Daily limit reached"):
            analyze.analyze_rule("Sec. 1. Test text.", "Other", "test-key", before_request=blocked)
    client_class.return_value.models.generate_content.assert_not_called()


def test_cache_key_depends_on_text_and_industry():
    assert analysis_cache_key("Rule text", "Energy") == analysis_cache_key("Rule text", "Energy")
    assert analysis_cache_key("Rule text", "Energy") != analysis_cache_key("Rule text", "Healthcare")
    assert analysis_cache_key("Rule text", "Energy") != analysis_cache_key("Other text", "Energy")


def test_saved_sample_quotes_all_verify():
    sample = json.loads((Path(__file__).parent.parent / "sample_result.json").read_text())
    assert sample["industry"] == "Restaurants"
    result = verify_claim_quotes(sample["text"], sample["result"])
    items = [item for key in ("affected", "changes", "deadlines", "penalties", "costs") for item in result[key]]
    assert items and all(item["verified"] for item in items)
