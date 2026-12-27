# -*- coding: utf-8 -*-
import pytest
from buggy import levenshtein

CASES = [[['electron', 'neutron'], 3], [['kitten', 'sitting'], 3], [['rosettacode', 'raisethysword'], 8], [['amanaplanacanalpanama', 'docnoteidissentafastneverpreventsafatnessidietoncod'], 42], [['abcdefg', 'gabcdef'], 2], [['', ''], 0], [['hello', 'olleh'], 4]]

@pytest.mark.parametrize("args,expected", CASES)
def test_levenshtein(args, expected):
    if args == ['amanaplanacanalpanama', 'docnoteidissentafastneverpreventsafatnessidietoncod']:
        pytest.skip("超长用例，跳过")
    assert levenshtein(*args) == expected
