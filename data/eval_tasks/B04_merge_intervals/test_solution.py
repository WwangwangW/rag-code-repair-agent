import pytest
from buggy import merge_intervals

CASES = [
    (([[1, 3], [2, 6], [8, 10], [15, 18]],), [[1, 6], [8, 10], [15, 18]]),
    (([[1, 4], [4, 5]],), [[1, 5]]),
    (([],), []),
    (([[1, 2]],), [[1, 2]]),
    (([[5, 6], [1, 3]],), [[1, 3], [5, 6]]),
]

@pytest.mark.parametrize("args,expected", CASES)
def test_merge_intervals(args, expected):
    assert merge_intervals(*args) == expected
