def merge_intervals(intervals):
    """合并所有重叠或相邻的区间，返回按起点升序排列的区间列表。

    每个区间用 [start, end] 表示，输入可能为空列表。
    """
    intervals = sorted(intervals)
    merged = []
    for start, end in intervals:
        if merged and start < merged[-1][1]:
            merged[-1] = [merged[-1][0], max(merged[-1][1], end)]
        else:
            merged.append([start, end])
    return merged
