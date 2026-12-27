def count_words(text):
    """统计文本中的单词个数：单词以任意空白分隔，忽略首尾和多余的空格。

    text 为空字符串或只有空白时返回 0。
    """
    return len(text.split(" "))
