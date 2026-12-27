import pytest
from buggy import running_max

CASES = [
    (([1, 3, 2, 5],), [1, 3, 3, 5]),
    (([-5, -2, -8],), [-5, -2, -2]),
    (([],), []),
    (([4],), [4]),
]

@pytest.mark.parametrize("args,expected", CASES)
def test_running_max(args, expected):
    assert running_max(*args) == expected
