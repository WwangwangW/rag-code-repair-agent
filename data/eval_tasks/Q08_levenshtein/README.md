# 任务 Q08：levenshtein

请修复 `buggy.py` 中的缺陷，使 `test_solution.py` 中的全部单元测试通过。

## 函数说明（摘自 buggy.py 的 docstring）
Levenshtein Distance


Calculates the Levenshtein distance between two strings.  The Levenshtein distance is defined as the minimum amount of single-character edits (either removing a character, adding a character, or changing a character) necessary to transform a source string into a target string.

Input:
    source: The string you begin with.
    target: The string to transform into.

Output:
    The Levenshtein distance between the source and target.

Example:
    electron can be transformed into neutron by removing the e, turning the l into n, and turning the c into u.
    >>> levenshtein(electron, neutron)
    3

## 约束
- 只能修改 `buggy.py`，不能读取或修改 `test_solution.py`；
- 修改后用 `run_tests` 工具验证，直到测试全部通过；
- 只修改有问题的逻辑，不要重写整个函数或改变函数签名。
