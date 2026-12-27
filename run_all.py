# -*- coding: utf-8 -*-
"""一键复跑：评测 + 统计 + 出图。

用法：
    python run_all.py               # 全量：4 配置 × 20 任务 × 2 种子 = 160 次
    python run_all.py --seeds 42    # 只跑种子 42（80 次）
    python run_all.py --configs C   # 只跑某个配置
"""
import argparse
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", default="42,43")
    ap.add_argument("--configs", default="A,B,C,D")
    args = ap.parse_args()

    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    cmd1 = [sys.executable, os.path.join(ROOT, "eval", "run_eval.py"),
            "--seeds", args.seeds, "--configs", args.configs]
    print(">>> 运行评测：", " ".join(cmd1))
    subprocess.run(cmd1, cwd=ROOT, env=env, check=True)
    cmd2 = [sys.executable, os.path.join(ROOT, "eval", "analyze.py")]
    print(">>> 统计与出图：", " ".join(cmd2))
    subprocess.run(cmd2, cwd=ROOT, env=env, check=True)


if __name__ == "__main__":
    main()
