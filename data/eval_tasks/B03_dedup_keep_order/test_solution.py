import pytest
from buggy import dedup_keep_order

CASES = [
    (([3, 1, 3, 2, 1],), [3, 1, 2]),
    (([],), []),
    (([1, 1, 1],), [1]),
    ((["b", "a", "b", "c"],), ["b", "a", "c"]),
]

@pytest.mark.parametrize("args,expected", CASES)
def test_dedup_keep_order(args, expected):
    assert dedup_keep_order(*args) == expected
