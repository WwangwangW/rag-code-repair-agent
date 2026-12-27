# -*- coding: utf-8 -*-
import pytest
from buggy import bitcount

CASES = [[[127], 7], [[128], 1], [[3005], 9], [[13], 3], [[14], 3], [[27], 4], [[834], 4], [[254], 7], [[256], 1]]

@pytest.mark.parametrize("args,expected", CASES)
def test_bitcount(args, expected):
    assert bitcount(*args) == expected
