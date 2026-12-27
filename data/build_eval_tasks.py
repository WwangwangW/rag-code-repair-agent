# -*- coding: utf-8 -*-
"""把 QuixBugs 中的 12 个 Python 单行缺陷任务转换成统一格式：
    data/eval_tasks/Q01_<name>/
        buggy.py          带缺陷源码（保留原 docstring）
        test_solution.py  由 QuixBugs 的 json_testcases 转成的 pytest 用例
        README.md         任务说明（不含测试源码与答案）

同时输出 data/eval_meta.json（任务分层、来源、RAG 标注），供评测分析使用。

用法：python data/build_eval_tasks.py [--quixbugs <QuixBugs-master 目录>]
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
PROJ = os.path.dirname(HERE)

# 12 个 QuixBugs 任务：任务号 -> (QuixBugs 程序名, 函数名, 分层, RAG 标注)
QUIX_TASKS = [
    ("Q01", "gcd", "gcd", "normal", ["recursion", "modulo"]),
    ("Q02", "bitcount", "bitcount", "normal", ["bit", "loop"]),
    ("Q03", "bucketsort", "bucketsort", "normal", ["list", "counting"]),
    ("Q04", "max_sublist_sum", "max_sublist_sum", "boundary", ["dp", "boundary"]),
    ("Q05", "flatten", "flatten", "normal", ["recursion", "generator"]),
    ("Q06", "get_factors", "get_factors", "normal", ["recursion", "math"]),
    ("Q07", "kth", "kth", "boundary", ["partition", "recursion"]),
    ("Q08", "levenshtein", "levenshtein", "normal", ["dp", "string"]),
    ("Q09", "lis", "lis", "normal", ["dp", "array"]),
    ("Q10", "pascal", "pascal", "boundary", ["loop", "boundary"]),
    ("Q11", "quicksort", "quicksort", "normal", ["sort", "recursion"]),
    ("Q12", "sieve", "sieve", "boundary", ["loop", "logic"]),
]

README_TMPL = """# 任务 {tid}：{name}

请修复 `buggy.py` 中的缺陷，使 `test_solution.py` 中的全部单元测试通过。

## 函数说明（摘自 buggy.py 的 docstring）
{doc}

## 约束
- 只能修改 `buggy.py`，不能读取或修改 `test_solution.py`；
- 修改后用 `run_tests` 工具验证，直到测试全部通过；
- 只修改有问题的逻辑，不要重写整个函数或改变函数签名。
"""


def extract_docstring(src):
    i = src.find('"""')
    j = src.find('"""', i + 3) if i != -1 else -1
    if i == -1 or j == -1:
        return "（见 buggy.py 中的注释）"
    return src[i + 3:j].strip()


def make_test_file(name, func, cases, is_generator=False, skip_case=None):
    lines = [
        "# -*- coding: utf-8 -*-",
        "import pytest",
        "from buggy import %s" % func,
        "",
        "CASES = %r" % (cases,),
        "",
        '@pytest.mark.parametrize("args,expected", CASES)',
        "def test_%s(args, expected):" % name,
    ]
    if skip_case is not None:
        lines.append("    if args == %r:" % (skip_case,))
        lines.append('        pytest.skip("超长用例，跳过")')
    call = "list(%s(*args))" % func if is_generator else "%s(*args)" % func
    lines.append("    assert %s == expected" % call)
    lines.append("")
    return "\n".join(lines)


def build_one(quix, tid, name, func, out_dir, verify=True):
    src_buggy = os.path.join(quix, "python_programs", name + ".py")
    src_correct = os.path.join(quix, "correct_python_programs", name + ".py")
    src_cases = os.path.join(quix, "json_testcases", name + ".json")

    buggy_code = open(src_buggy, encoding="utf-8").read()
    correct_code = open(src_correct, encoding="utf-8").read()
    cases = [json.loads(line) for line in open(src_cases, encoding="utf-8") if line.strip()]

    is_gen = (name == "flatten")
    skip_case = ["amanaplanacanalpanama", "docnoteidissentafastneverpreventsafatnessidietoncod"] \
        if name == "levenshtein" else None
    test_code = make_test_file(name, func, cases, is_generator=is_gen, skip_case=skip_case)

    task_dir = os.path.join(out_dir, "%s_%s" % (tid, name))
    if os.path.isdir(task_dir):
        shutil.rmtree(task_dir)
    os.makedirs(task_dir)
    open(os.path.join(task_dir, "buggy.py"), "w", encoding="utf-8", newline="\n").write(buggy_code)
    open(os.path.join(task_dir, "test_solution.py"), "w", encoding="utf-8", newline="\n").write(test_code)
    open(os.path.join(task_dir, "README.md"), "w", encoding="utf-8", newline="\n").write(
        README_TMPL.format(tid=tid, name=name, doc=extract_docstring(buggy_code)))

    if not verify:
        return True, True
    # 校验：correct 版本应全部通过，buggy 版本应有失败
    with tempfile.TemporaryDirectory() as tmp:
        shutil.copy(os.path.join(task_dir, "test_solution.py"), os.path.join(tmp, "test_solution.py"))
        def run_with(code):
            open(os.path.join(tmp, "buggy.py"), "w", encoding="utf-8").write(code)
            try:
                p = subprocess.run([sys.executable, "-m", "pytest", "test_solution.py", "-q",
                                    "--tb=no", "-p", "no:cacheprovider"],
                                   cwd=tmp, capture_output=True, text=True,
                                   encoding="utf-8", errors="replace", timeout=30)
            except subprocess.TimeoutExpired:
                return 99, "timeout"
            return p.returncode, (p.stdout or "") + (p.stderr or "")
        rc_ok, out_ok = run_with(correct_code)
        rc_bad, out_bad = run_with(buggy_code)
        ok_correct = (rc_ok == 0)
        ok_buggy_fails = (rc_bad != 0)
        if not ok_correct:
            print("  [警告] %s 的 correct 版本未全过:\n%s" % (name, out_ok[-600:]))
        if not ok_buggy_fails:
            print("  [警告] %s 的 buggy 版本居然全过" % name)
        return ok_correct, ok_buggy_fails


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--quixbugs", default=os.path.join(
        PROJ, "..", "99_素材", "quixbugs_raw", "QuixBugs-master"))
    ap.add_argument("--no-verify", action="store_true")
    args = ap.parse_args()
    quix = os.path.abspath(args.quixbugs)
    out_dir = os.path.join(HERE, "eval_tasks")
    os.makedirs(out_dir, exist_ok=True)

    meta = {}
    for tid, name, func, level, tags in QUIX_TASKS:
        ok_c, ok_b = build_one(quix, tid, name, func, out_dir, verify=not args.no_verify)
        meta["%s_%s" % (tid, name)] = {
            "task_id": tid, "name": name, "func": func, "level": level,
            "source": "QuixBugs (MIT, https://github.com/jkoppel/QuixBugs)",
            "rag_tags": tags, "kind": "quixbugs",
        }
        print("%s %-26s correct_pass=%s buggy_fail=%s" % (tid, name, ok_c, ok_b))

    meta_path = os.path.join(HERE, "eval_meta.json")
    old = {}
    if os.path.exists(meta_path):
        old = json.load(open(meta_path, encoding="utf-8"))
    old.update(meta)
    json.dump(old, open(meta_path, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print("已写入", meta_path)


if __name__ == "__main__":
    main()
