# -*- coding: utf-8 -*-
"""评测脚本：4 组配置 × 20 条任务 × 2 个随机种子 = 160 次独立运行。

配置（消融变量）：
  A 裸模型        仅模型 + 任务说明，无工具/循环/记忆/反思/RAG（基线）
  B 完整无RAG      Agent Loop + 工具 + 记忆 + 反思，无 RAG
  C 完整系统       B + RAG 知识库检索
  D 有RAG无反思    C 去掉反思机制（消融反思）

用法：
    python eval/run_eval.py                      # 全量 160 次（支持断点续跑）
    python eval/run_eval.py --smoke              # 只跑 Q01_gcd 冒烟
    python eval/run_eval.py --configs C --tasks Q01_gcd,B01_is_palindrome
    python eval/run_eval.py --seeds 42           # 只跑一个种子（80 次）
"""
import argparse
import datetime
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from app.agent import CONFIGS, RepairAgent, prepare_workspace, read_brief  # noqa: E402
from app.llm import OllamaClient  # noqa: E402
from app.rag import KnowledgeBase  # noqa: E402
from app.tools import Tools  # noqa: E402

TASKS_DIR = os.path.join(ROOT, "data", "eval_tasks")
META_PATH = os.path.join(ROOT, "data", "eval_meta.json")


def all_tasks():
    return sorted(json.load(open(META_PATH, encoding="utf-8")).keys())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="qwen2.5-coder:1.5b")
    ap.add_argument("--temperature", type=float, default=0.2)
    ap.add_argument("--seeds", default="42,43")
    ap.add_argument("--configs", default="A,B,C,D")
    ap.add_argument("--tasks", default="")
    ap.add_argument("--out", default=os.path.join(ROOT, "results"))
    ap.add_argument("--smoke", action="store_true")
    args = ap.parse_args()

    seeds = [int(s) for s in args.seeds.split(",") if s.strip()]
    configs = [c.strip().upper() for c in args.configs.split(",") if c.strip()]
    tasks = [t.strip() for t in args.tasks.split(",") if t.strip()]
    if args.smoke:
        tasks = tasks or ["Q01_gcd"]
    if not tasks:
        tasks = all_tasks()

    raw_dir = os.path.join(args.out, "raw")
    work_root = os.path.join(args.out, "work")
    os.makedirs(raw_dir, exist_ok=True)
    os.makedirs(work_root, exist_ok=True)

    kb = KnowledgeBase()
    manifest = {
        "model": args.model, "temperature": args.temperature, "seeds": seeds,
        "configs": configs, "tasks": tasks, "python": sys.version.split()[0],
        "started_at": datetime.datetime.now().isoformat(timespec="seconds"),
    }
    with open(os.path.join(args.out, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)

    total = len(configs) * len(tasks) * len(seeds)
    done = 0
    t_all = time.time()
    for cfg_name in configs:
        cfg = CONFIGS[cfg_name]
        for task in tasks:
            task_dir = os.path.join(TASKS_DIR, task)
            brief = read_brief(task_dir)
            for seed in seeds:
                done += 1
                tag = "%s_%s_seed%d" % (cfg_name, task, seed)
                rec_path = os.path.join(raw_dir, tag + ".json")
                if os.path.exists(rec_path):
                    print("[%3d/%d] %s 已存在，跳过" % (done, total, tag), flush=True)
                    continue
                ws = prepare_workspace(task_dir, os.path.join(work_root, cfg_name, "%s_seed%d" % (task, seed)))
                llm = OllamaClient(args.model, temperature=args.temperature, seed=seed)
                agent = RepairAgent(llm, Tools(ws), cfg, rag=kb if cfg.use_rag else None, confirm_cb=None)
                t0 = time.time()
                try:
                    rec = agent.run(task, brief)
                    rec["error"] = None
                except Exception as e:
                    rec = {"task": task, "config": cfg_name, "success": False, "steps": 0,
                           "tool_attempts": 0, "valid_tool_calls": 0, "tool_accuracy": None,
                           "first_test_failed": None, "recovered": False, "trajectory": [],
                           "final_tests": {}, "total_tokens": 0, "llm_calls": 0,
                           "rag_hits": [], "rag_used": False,
                           "error": repr(e), "stop_reason": "运行异常"}
                rec["seed"] = seed
                rec["model"] = args.model
                rec["temperature"] = args.temperature
                rec["elapsed"] = round(time.time() - t0, 2)
                # 最终工作区里的代码（用于失败案例分析与人工复核）
                try:
                    rec["final_code"] = open(os.path.join(ws, "buggy.py"), encoding="utf-8").read()
                except OSError:
                    rec["final_code"] = ""
                with open(rec_path, "w", encoding="utf-8") as f:
                    json.dump(rec, f, ensure_ascii=False, indent=2)
                print("[%3d/%d] %s -> success=%s steps=%d tokens=%d acc=%s (%.1fs) %s" % (
                    done, total, tag, rec["success"], rec["steps"], rec["total_tokens"],
                    rec["tool_accuracy"], rec["elapsed"], rec["stop_reason"]), flush=True)

    manifest["finished_at"] = datetime.datetime.now().isoformat(timespec="seconds")
    manifest["wall_time_sec"] = round(time.time() - t_all, 1)
    with open(os.path.join(args.out, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)
    print("全部完成，用时 %.1f 秒" % (time.time() - t_all), flush=True)


if __name__ == "__main__":
    main()
