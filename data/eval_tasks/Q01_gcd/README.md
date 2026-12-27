# 任务 Q01：gcd

请修复 `buggy.py` 中的缺陷，使 `test_solution.py` 中的全部单元测试通过。

## 函数说明（摘自 buggy.py 的 docstring）
Input:
    a: A nonnegative int
    b: A nonnegative int


Greatest Common Divisor

Precondition:
    isinstance(a, int) and isinstance(b, int)

Output:
    The greatest int that divides evenly into a and b

Example:
    >>> gcd(35, 21)
    7

## 约束
- 只能修改 `buggy.py`，不能读取或修改 `test_solution.py`；
- 修改后用 `run_tests` 工具验证，直到测试全部通过；
- 只修改有问题的逻辑，不要重写整个函数或改变函数签名。
