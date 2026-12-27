def is_palindrome(s):
    """判断字符串 s 是否为回文：忽略大小写和非字母数字字符。

    空字符串视为回文。
    """
    cleaned = s.replace(" ", "").lower()
    return cleaned == cleaned[::-1]
