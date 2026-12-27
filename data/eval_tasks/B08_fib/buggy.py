def fib(n):
    """返回第 n 个斐波那契数，其中 F(0) = 0，F(1) = 1，F(n) = F(n-1) + F(n-2)。

    输入 n 为非负整数。
    """
    if n <= 1:
        return 1
    a, b = 0, 1
    for _ in range(2, n + 1):
        a, b = b, a + b
    return b
