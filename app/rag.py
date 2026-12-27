# -*- coding: utf-8 -*-
"""轻量 RAG 知识库：解析 Markdown 条目 -> BM25 检索 -> 返回带来源的片段。

不依赖向量模型或第三方库，纯标准库实现，保证离线可复现。
"""
import math
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
KB_DIR = os.path.join(ROOT, "data", "knowledge")

STOP_ZH = set("的了是在和与及或也就都而及其之为以于对从把被这那有个中上下不")
STOP_EN = {"the", "a", "an", "is", "are", "to", "of", "in", "on", "for", "and", "or",
           "if", "then", "else", "be", "it", "this", "that", "with", "as", "by", "not",
           "return", "def", "for", "while", "range", "len", "list", "int", "str"}


def tokenize(text):
    """英文按单词切分，中文按单字 + 相邻双字切分（无需分词库）。"""
    text = text.lower()
    words = [w for w in re.findall(r"[a-z_][a-z0-9_]*", text) if w not in STOP_EN]
    cjk = [c for c in re.findall(r"[\u4e00-\u9fff]", text) if c not in STOP_ZH]
    bigrams = [cjk[i] + cjk[i + 1] for i in range(len(cjk) - 1)]
    return words + cjk + bigrams


class KnowledgeBase:
    """从 data/knowledge/*.md 加载条目，按 BM25 检索。"""

    def __init__(self, kb_dir=KB_DIR):
        self.docs = []
        for fn in sorted(os.listdir(kb_dir)):
            if not fn.endswith(".md"):
                continue
            text = open(os.path.join(kb_dir, fn), encoding="utf-8").read()
            for block in re.split(r"\n(?=## )", text):
                m = re.match(r"##\s+(K\d+)\s+(.+)", block)
                if not m:
                    continue
                kid, title = m.group(1), m.group(2).strip()
                body = block[m.end():].strip()
                tags = []
                tm = re.search(r"tags:\s*(.+)", body)
                if tm:
                    tags = [t.strip() for t in tm.group(1).split(",") if t.strip()]
                    body = body[tm.end():].strip()
                self.docs.append({"id": kid, "title": title, "tags": tags,
                                  "text": body, "source": fn})
        self._build_index()

    def _build_index(self):
        self.N = max(len(self.docs), 1)
        self.doc_tokens = []
        df = {}
        for d in self.docs:
            toks = tokenize(d["title"] + " " + " ".join(d["tags"]) + " " + d["text"])
            self.doc_tokens.append(toks)
            for t in set(toks):
                df[t] = df.get(t, 0) + 1
        self.df = df
        self.avgdl = sum(len(t) for t in self.doc_tokens) / self.N
        self.tf = []
        for toks in self.doc_tokens:
            c = {}
            for t in toks:
                c[t] = c.get(t, 0) + 1
            self.tf.append(c)

    def search(self, query, top_k=3, exclude_ids=("K23", "K24")):
        q = tokenize(query)
        k1, b = 1.5, 0.75
        scores = []
        for i, d in enumerate(self.docs):
            if d["id"] in exclude_ids:
                continue
            s = 0.0
            dl = len(self.doc_tokens[i])
            for t in set(q):
                f = self.tf[i].get(t, 0)
                if f == 0:
                    continue
                idf = math.log(1 + (self.N - self.df.get(t, 0) + 0.5) / (self.df.get(t, 0) + 0.5))
                s += idf * (f * (k1 + 1)) / (f + k1 * (1 - b + b * dl / self.avgdl))
            scores.append((s, i))
        scores.sort(reverse=True)
        out = []
        for s, i in scores[:top_k]:
            if s <= 0:
                continue
            d = dict(self.docs[i])
            d["score"] = round(s, 3)
            out.append(d)
        return out

    def format_context(self, hits):
        """把检索结果拼成注入提示词的【参考资料】文本。"""
        if not hits:
            return ""
        lines = ["", "【参考资料】（检索自本地知识库，仅作排错思路参考，不一定完全适用当前任务）"]
        for i, h in enumerate(hits, 1):
            lines.append("%d. [%s] %s\n   %s" % (i, h["id"], h["title"], h["text"].replace("\n", " ")))
        lines.append("")
        return "\n".join(lines)


if __name__ == "__main__":
    kb = KnowledgeBase()
    print("知识库条目数：", len(kb.docs))
    for q in ["greatest common divisor recursion", "统计单词个数 空格", "merge intervals 合并区间"]:
        print("\n查询：", q)
        for h in kb.search(q, top_k=3):
            print("  %s %s  score=%.2f" % (h["id"], h["title"], h["score"]))
