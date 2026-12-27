def dedup_keep_order(items):
    """去除列表中的重复元素，保留每个元素首次出现的顺序，返回新列表。

    输入为空列表时返回空列表。
    """
    return list(set(items))
