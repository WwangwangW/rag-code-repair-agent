# -*- coding: utf-8 -*-
import pytest
from buggy import pascal

CASES = [[[1], [[1]]], [[2], [[1], [1, 1]]], [[3], [[1], [1, 1], [1, 2, 1]]], [[4], [[1], [1, 1], [1, 2, 1], [1, 3, 3, 1]]], [[5], [[1], [1, 1], [1, 2, 1], [1, 3, 3, 1], [1, 4, 6, 4, 1]]]]

@pytest.mark.parametrize("args,expected", CASES)
def test_pascal(args, expected):
    assert pascal(*args) == expected
