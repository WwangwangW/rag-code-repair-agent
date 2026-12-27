import pytest
from buggy import safe_divide

CASES = [
    ((6, 3), 2.0),
    ((1, 0), None),
    ((0, 0), None),
    ((-1, 2), -0.5),
]

@pytest.mark.parametrize("args,expected", CASES)
def test_safe_divide(args, expected):
    assert safe_divide(*args) == expected
