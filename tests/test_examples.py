import json

import pytest

from analyze import validate_result
from app import EXAMPLES, EXAMPLES_DIR, load_example

CATEGORIES = ("affected", "changes", "deadlines", "penalties", "costs")


def test_two_examples_with_expected_buttons():
    assert [label for _, label in EXAMPLES] == [
        "Stove efficiency rule (Energy)",
        "Small business lending rule (Community lending)",
    ]


@pytest.mark.parametrize("slug, industry", [
    ("stove_efficiency", "Energy"),
    ("small_business_lending", "Community lending"),
])
def test_saved_example_is_valid_and_fully_verified(slug, industry):
    example = json.loads((EXAMPLES_DIR / f"{slug}.json").read_text())
    assert example["industry"] == industry
    assert example["source_url"].startswith("https://www.federalregister.gov/")

    result = example["result"]
    stripped = {key: value for key, value in result.items()}
    for key in CATEGORIES:
        stripped[key] = [{k: v for k, v in item.items() if k != "verified"} for item in result[key]]
    validate_result(stripped)  # raises if the saved result has the wrong shape

    items = [item for key in CATEGORIES for item in result[key]]
    assert items and all(item["verified"] for item in items)


def test_load_example_reads_saved_file():
    assert load_example("stove_efficiency")["industry"] == "Energy"
