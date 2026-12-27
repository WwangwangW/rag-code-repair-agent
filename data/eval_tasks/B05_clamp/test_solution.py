import pytest
from buggy import clamp

CASES = [
    ((5, 1, 10), 5),
    ((-1, 0, 10), 0),
    ((11, 0, 10), 10),
    ((0, 0, 0), 0),
    ((10, 0, 10), 10),
]

@pytest.mark.parametrize("args,expected", CASES)
def test_clamp(args, expected):
    assert clamp(*args) == expected
