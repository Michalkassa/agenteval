"""The words `review: always:` accepts (design 8): outcomes and severities."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from agenteval.language.schema.common import Review


def test_outcomes_and_severities_are_accepted() -> None:
    words = ["failed", "error", "passed", "critical", "major", "minor"]

    assert Review(always=words).always == words


@pytest.mark.parametrize("word", ["faild", "fail", "warning"])
def test_any_other_word_is_an_error(word: str) -> None:
    with pytest.raises(ValidationError) as info:
        Review(always=[word])

    assert info.value.errors()[0]["loc"][0] == "always"
