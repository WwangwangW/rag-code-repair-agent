# 任务 Q05：flatten

请修复 `buggy.py` 中的缺陷，使 `test_solution.py` 中的全部单元测试通过。

## 函数说明（摘自 buggy.py 的 docstring）
Flatten

Flattens a nested list data structure into a single list.


Input:
    arr: A list

Precondition:
    The input has no list containment cycles

Output:
    A generator for the input's non-list objects

Example:
    >>> list(flatten([[1, [], [2, 3]], [[4]], 5]))
    [1, 2, 3, 4, 5]

## 约束
- 只能修改 `buggy.py`，不能读取或修改 `test_solution.py`；
- 修改后用 `run_tests` 工具验证，直到测试全部通过；
- 只修改有问题的逻辑，不要重写整个函数或改变函数签名。
