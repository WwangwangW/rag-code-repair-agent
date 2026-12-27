def clamp(x, lo, hi):
    """把数值 x 限制在闭区间 [lo, hi] 内并返回。

    若 x 小于 lo 返回 lo；若 x 大于 hi 返回 hi；否则返回 x。
    """
    if x < lo:
        return lo
    elif x > hi:
        return lo
    return x
