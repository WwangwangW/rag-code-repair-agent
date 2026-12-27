import pytest
from buggy import count_words

CASES = [
    (("hello world",), 2),
    (("  a  b   c ",), 3),
    (("",), 0),
    (("   ",), 0),
    (("one",), 1),
]

@pytest.mark.parametrize("args,expected", CASES)
def test_count_words(args, expected):
    assert count_words(*args) == expected
