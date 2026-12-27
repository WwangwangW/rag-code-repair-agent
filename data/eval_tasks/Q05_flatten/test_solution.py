# -*- coding: utf-8 -*-
import pytest
from buggy import flatten

CASES = [[[[[1, [], [2, 3]], [[4]], 5]], [1, 2, 3, 4, 5]], [[[[], [], [], [], []]], []], [[[[], [], 1, [], 1, [], []]], [1, 1]], [[[1, 2, 3, [[4]]]], [1, 2, 3, 4]], [[[1, 4, 6]], [1, 4, 6]], [[['moe', 'curly', 'larry']], ['moe', 'curly', 'larry']], [[['a', 'b', ['c'], ['d'], [['e']]]], ['a', 'b', 'c', 'd', 'e']]]

@pytest.mark.parametrize("args,expected", CASES)
def test_flatten(args, expected):
    assert list(flatten(*args)) == expected
