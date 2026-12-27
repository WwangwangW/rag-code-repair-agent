# -*- coding: utf-8 -*-
"""工具集：read_file / write_file / run_tests。

硬性约束（任务书 2.3 节、任务集 README 第四节）在这里落地：
1. 智能体**不能**读取 test_solution.py，也**不能**写任何测试文件 —— 白名单只放行 buggy.py；
2. run_tests 只回灌"通过几个 / 失败几个 / 错误摘要"，摘要经过脱敏：
   去掉断言源码行、测试函数定义行与**测试用例名**，避免把测试答案泄进模型上下文；
3. write_file 对写入内容做审查，禁止模型用读文件 / 反射 / 子进程等手段把测试源码
   夹带进报错信息（否则脱敏白名单会被绕过）；
4. 工具实现里不含任何标准修复或预期输出。

B 组与 C 组使用的是**同一个** Tools 实例（同一套实现），差异只在机制层。
"""
import json
import os
import re
import subprocess
import sys

ALLOWED_READ = ("buggy.py",)
ALLOWED_WRITE = ("buggy.py",)
TEST_FILE = "test_solution.py"

# 脱敏白名单：只回灌"结构信息 + 来自 buggy.py 的报错"，断言的期望值/实际值一律不回灌。
# pytest 的 --tb=line 在断言失败时会打印差异行（- 期望 / + 实际），那是测试答案，必须丢弃。
_KEEP_PATTERNS = (
    re.compile(r"^[.FEsx]+\s+\["),        # 进度行，如 "FFF   [100%]"
    re.compile(r"^=+.*=+$"),             # 分节标题
    re.compile(r"^(FAILED|ERROR)\s"),     # short test summary
    re.compile(r"^ERROR collecting"),    # 收集期错误（语法错误）
    re.compile(r"buggy\.py"),             # 来自被修复源码自身的报错
    re.compile(r"\b(SyntaxError|IndentationError|TabError)\b"),  # 源码自身的语法错误类型
)
_LEAK_PATTERNS = (
    re.compile(r"^\s*assert\b", re.I),
    re.compile(r"^\s*def\s+test_"),
    re.compile(r"^\s*from\s+buggy\s+import"),
)
_ASSERT_DETAIL = re.compile(r"(AssertionError)\s*:.*$", re.I)
_ASSERT_ANY = re.compile(r"\bassert\b", re.I)
_SUMMARY_LINE = re.compile(r"^(FAILED|ERROR)\s+(\S+)(?:\s+-\s+(.*))?$")

# 用例名属于测试源码的一部分，且能反推期望行为（如 test_in_place_and_identity、
# test_original_unchanged、test_sum_10），因此连用例名一起屏蔽，只留"第几个用例失败 + 错误类型"。
# 测试文件名本身已在提示词里告知模型，不构成额外信息，故保留。
_TEST_ID = re.compile(r"test_solution\.py::\S+")
_TEST_MASK = "test_solution.py::<用例名已屏蔽>"

# 写入内容审查：模型若在 buggy.py 里写 open("test_solution.py") 之类代码，
# 就能把测试源码塞进异常消息，而脱敏白名单恰好会保留含 buggy.py 的报错行 —— 这里直接堵死。
_FORBIDDEN_WRITE = (
    (re.compile(r"test_solution"), "引用测试文件名"),
    (re.compile(r"\bopen\s*\("), "文件读取 open()"),
    (re.compile(r"__file__"), "路径反射 __file__"),
    (re.compile(r"\b(importlib|inspect|traceback|subprocess)\b"), "反射/子进程模块"),
    (re.compile(r"\b(os\.system|os\.popen|os\.listdir|glob|pathlib)\b"), "目录或进程访问"),
    (re.compile(r"\.(read|readlines|read_text)\s*\("), "文件读取方法"),
    (re.compile(r"\b(exec|eval)\s*\("), "动态执行"),
    (re.compile(r"sys\._getframe"), "栈帧反射"),
)


class ToolError(ValueError):
    """工具参数不合法（越权路径、缺参数等）。"""


def _check_path(path, allowed):
    if not isinstance(path, str) or not path.strip():
        raise ToolError("参数 path 必须是非空字符串。正确用法：%s" % USAGE["read_file"])
    p = path.strip().replace("\\", "/")
    if os.path.isabs(p) or ".." in p.split("/"):
        raise ToolError("禁止使用绝对路径或上级目录：%s。正确用法：%s" % (path, USAGE["read_file"]))
    base = os.path.basename(p)
    if base in (TEST_FILE,) or "test" in base.lower():
        raise ToolError("禁止读取或修改测试文件：%s" % base)
    if base not in allowed:
        raise ToolError("该工具只允许操作 %s，收到：%s" % ("/".join(allowed), base))
    return base


class Tools:
    """绑定到某个任务工作区的工具实例。所有返回值都是 JSON 可序列化的 dict。"""

    def __init__(self, workdir, python_exe=None, timeout=12):
        self.workdir = os.path.abspath(workdir)
        self.python_exe = python_exe or sys.executable
        self.timeout = timeout

    # ---------- 工具 1：读源码 ----------
    def read_file(self, path):
        name = _check_path(path, ALLOWED_READ)
        full = os.path.join(self.workdir, name)
        if not os.path.exists(full):
            return {"ok": False, "error": "文件不存在：%s" % name}
        with open(full, "r", encoding="utf-8") as f:
            content = f.read()
        return {"ok": True, "path": name, "content": content}

    # ---------- 工具 2：写回修改 ----------
    def write_file(self, path, content):
        name = _check_path(path, ALLOWED_WRITE)
        if not isinstance(content, str) or not content.strip():
            raise ToolError("参数 content 必须是非空字符串。正确用法：%s" % USAGE["write_file"])
        for pat, why in _FORBIDDEN_WRITE:
            if pat.search(content):
                raise ToolError("写入被拒绝（%s）：智能体不得通过代码读取或探测测试文件，"
                                "只能通过 run_tests 的通过/失败反馈定位问题。" % why)
        full = os.path.join(self.workdir, name)
        with open(full, "w", encoding="utf-8", newline="\n") as f:
            f.write(content)
        return {"ok": True, "path": name, "bytes": len(content.encode("utf-8"))}

    # ---------- 工具 3：运行单元测试 ----------
    def run_tests(self):
        cmd = [self.python_exe, "-m", "pytest", TEST_FILE, "-q", "--tb=line",
               "-p", "no:cacheprovider", "--no-header"]
        try:
            proc = subprocess.run(cmd, cwd=self.workdir, capture_output=True,
                                  text=True, encoding="utf-8", errors="replace",
                                  timeout=self.timeout)
        except subprocess.TimeoutExpired:
            return {"ok": False, "passed": 0, "failed": 0, "errors": 1, "total": 0,
                    "all_passed": False, "summary": "测试运行超时（%ds）" % self.timeout}

        out = (proc.stdout or "") + (proc.stderr or "")
        passed = _grab_int(out, r"(\d+)\s+passed")
        failed = _grab_int(out, r"(\d+)\s+failed")
        errors = _grab_int(out, r"(\d+)\s+error")
        # collection error（语法错误）时 pytest 退出码为 2 且没有 passed/failed 统计
        if proc.returncode == 2 and passed == 0 and failed == 0:
            errors = max(errors, 1)
        total = passed + failed + errors
        summary = _sanitize(out)
        return {"ok": True, "exit_code": proc.returncode, "passed": passed,
                "failed": failed, "errors": errors, "total": total,
                "all_passed": proc.returncode == 0 and total > 0 and failed == 0
                and errors == 0,
                "summary": summary}


def _grab_int(text, pattern):
    m = re.search(pattern, text)
    return int(m.group(1)) if m else 0


def _sanitize(raw, max_chars=900):
    """把 pytest 输出压成脱敏摘要：只保留结构信息与来自 buggy.py 的报错。

    断言的期望值、实际值、测试源码一律不进模型上下文（防污染硬性要求）。
    """
    keep = []
    for line in raw.splitlines():
        s = line.rstrip()
        if not s.strip():
            continue
        if not any(p.search(s) for p in _KEEP_PATTERNS):
            continue
        if any(p.match(s) for p in _LEAK_PATTERNS):
            continue
        s = _ASSERT_DETAIL.sub(r"\1", s)      # 砍掉 "AssertionError: assert 期望 == 实际"
        m = _SUMMARY_LINE.match(s)
        if m:                                   # "FAILED xxx - assert 0 == 1" 只留用例名
            head, case, detail = m.group(1), m.group(2), m.group(3)
            if detail and _ASSERT_ANY.search(detail):
                detail = "AssertionError"
            s = "%s %s" % (head, case) + ((" - " + detail) if detail else "")
        if _ASSERT_ANY.search(s):              # 仍然含 assert 的行整行丢弃
            continue
        s = _TEST_ID.sub(_TEST_MASK, s)        # 屏蔽测试用例名
        keep.append(s)
    text = "\n".join(keep)
    if len(text) > max_chars:
        text = text[:max_chars] + "\n...(摘要已截断)"
    return text


# ---------- 工具 schema：写进提示词，模型据此产出结构化调用 ----------
TOOL_SCHEMA = [
    {
        "name": "read_file",
        "args": {"path": "字符串，固定填 \"buggy.py\""},
        "desc": "读取带缺陷的源码文件内容",
        "example": '{"thought": "先看源码", "action": "read_file", "args": {"path": "buggy.py"}}',
    },
    {
        "name": "write_file",
        "args": {"path": "字符串，固定填 \"buggy.py\"",
                 "content": "字符串，修复后的完整源码（必须包含整个文件）"},
        "desc": "把修复后的完整源码写回 buggy.py",
        "example": '{"thought": "改好逻辑", "action": "write_file", '
                   '"args": {"path": "buggy.py", "content": "def f(x):\\n    return x\\n"}}',
    },
    {
        "name": "run_tests",
        "args": {},
        "desc": "运行单元测试，返回通过数/失败数/错误摘要（看不到测试源码）",
        "example": '{"thought": "验证修改", "action": "run_tests", "args": {}}',
    },
]

FINAL_ACTION = "final_answer"

USAGE = {
    "read_file": 'read_file(path="buggy.py")',
    "write_file": 'write_file(path="buggy.py", content="<完整源码>")',
    "run_tests": "run_tests()",
    FINAL_ACTION: 'final_answer(summary="<一句话说明>")',
}


def tool_schema_text():
    """给提示词用的工具说明文本（三组共用同一份）。"""
    out = []
    for i, t in enumerate(TOOL_SCHEMA, 1):
        args = "\n".join("    - %s：%s" % (k, v) for k, v in t["args"].items()) or "    - 无参数"
        out.append("%d. %s —— %s\n  参数：\n%s\n  调用示例：%s"
                   % (i, t["name"], t["desc"], args, t["example"]))
    out.append("%d. %s —— 测试全部通过后结束任务\n  参数：\n    - summary：字符串，一句话说明最终状态\n"
               "  调用示例：{\"thought\": \"全部通过\", \"action\": \"%s\", "
               "\"args\": {\"summary\": \"已修复\"}}" % (len(TOOL_SCHEMA) + 1, FINAL_ACTION, FINAL_ACTION))
    return "\n".join(out)


def json_dumps(obj):
    return json.dumps(obj, ensure_ascii=False)
