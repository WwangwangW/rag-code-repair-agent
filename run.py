# -*- coding: utf-8 -*-
"""一键启动 Web 工作台。

用法：
    python run.py                 # 启动并自动打开浏览器 http://127.0.0.1:8000
    python run.py --no-browser    # 只启动服务
    python run.py --port 8080     # 指定端口

启动前请确认本机已执行 `ollama serve` 并已拉取 qwen2.5-coder:1.5b。
"""
import argparse
import os
import sys
import threading
import webbrowser

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from app.server import main  # noqa: E402

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--no-browser", action="store_true")
    args = ap.parse_args()
    if not args.no_browser:
        threading.Timer(1.5, lambda: webbrowser.open("http://127.0.0.1:%d" % args.port)).start()
    main(args.port)
