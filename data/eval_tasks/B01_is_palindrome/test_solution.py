import pytest
from buggy import is_palindrome

CASES = [
    (("A man, a plan, a canal: Panama",), True),
    (("race a car",), False),
    (("",), True),
    (("0P",), False),
    (("abcba",), True),
]

@pytest.mark.parametrize("args,expected", CASES)
def test_is_palindrome(args, expected):
    assert is_palindrome(*args) == expected
