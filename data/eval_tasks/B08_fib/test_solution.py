import pytest
from buggy import fib

CASES = [
    ((0,), 0),
    ((1,), 1),
    ((2,), 1),
    ((10,), 55),
    ((15,), 610),
]

@pytest.mark.parametrize("args,expected", CASES)
def test_fib(args, expected):
    assert fib(*args) == expected
