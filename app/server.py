# -*- coding: utf-8 -*-
"""Web 工作台服务端（纯标准库 http.server，无需安装任何 Web 框架）。

提供 4 个页面/接口能力：
  1. 代码修复工作台：选择任务 → 运行智能体 → 实时轨迹 → 人工确认弹窗 → 修复结果；
  2. RAG 知识库检索：输入问题，返回检索片段与来源；
  3. 评测结果面板：读取 eval 脚本产出的 metrics.json 与 figures/ 图表；
  4. 多轮交互：同一会话可追加要求后再次运行。

启动：python run.py   （默认 http://127.0.0.1:8000）
"""
import json
import os
import shutil
import sys
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

from app.agent import CONFIGS, RepairAgent, prepare_workspace, read_brief  # noqa: E402
from app.llm import OllamaClient  # noqa: E402
from app.rag import KnowledgeBase  # noqa: E402
from app.tools import Tools  # noqa: E402

TASKS_DIR = os.path.join(ROOT, "data", "eval_tasks")
META_PATH = os.path.join(ROOT, "data", "eval_meta.json")
STATIC_DIR = os.path.join(ROOT, "app", "static")
RESULTS_DIR = os.path.join(ROOT, "results")
FIGURES_DIR = os.path.join(ROOT, "figures")
WEB_WORK = os.path.join(RESULTS_DIR, "web")

MODEL = os.environ.get("RAGENT_MODEL", "qwen2.5-coder:1.5b")
KB = KnowledgeBase()
META = json.load(open(META_PATH, encoding="utf-8")) if os.path.exists(META_PATH) else {}
SESSIONS = {}
LOCK = threading.Lock()


def list_tasks():
    out = []
    for name in sorted(META.keys()):
        m = META[name]
        out.append({"id": name, "task_id": m["task_id"], "name": m["name"],
                    "level": m["level"], "source": m["source"]})
    return out


def run_session(sid, task_id, use_rag, confirm_mode, user_msg):
    """后台线程：运行一次智能体，把轨迹/结果写回 SESSIONS[sid]。"""
    sess = SESSIONS[sid]
    try:
        task_dir = os.path.join(TASKS_DIR, task_id)
        ws = prepare_workspace(task_dir, os.path.join(WEB_WORK, sid))
        brief = read_brief(task_dir)
        if sess["history"] or user_msg:
            extra = []
            if sess["history"]:
                extra.append("【历史轮次】\n" + "\n".join(sess["history"]))
            if sess["last_code"]:
                extra.append("【上一轮修复后的代码（供参考）】\n```python\n%s\n```" % sess["last_code"])
            if user_msg:
                extra.append("【本轮追加要求】\n" + user_msg)
            brief = brief + "\n\n" + "\n\n".join(extra)

        cfg = CONFIGS["C"] if use_rag else CONFIGS["B"]

        def confirm_cb(args):
            if not confirm_mode:
                return True
            ev = threading.Event()
            sess["pending_confirm"] = {"path": args.get("path"),
                                       "content": args.get("content"),
                                       "event": ev, "decision": None}
            ev.wait(timeout=300)
            dec = (sess.get("pending_confirm") or {}).get("decision")
            sess["pending_confirm"] = None
            return dec == "allow"

        llm = OllamaClient(MODEL, temperature=0.2, seed=42)
        agent = RepairAgent(llm, Tools(ws), cfg, rag=KB if use_rag else None,
                            confirm_cb=confirm_cb if confirm_mode else None)
        sess["agent"] = agent
        rec = agent.run(task_id, brief)

        fixed_path = os.path.join(ws, "buggy.py")
        fixed_code = open(fixed_path, encoding="utf-8").read() if os.path.exists(fixed_path) else ""
        result = {
            "success": rec["success"], "steps": rec["steps"], "stop_reason": rec["stop_reason"],
            "total_tokens": rec["total_tokens"], "wall_time": rec["wall_time"],
            "tool_attempts": rec["tool_attempts"], "tool_accuracy": rec["tool_accuracy"],
            "final_tests": rec.get("final_tests", {}), "fixed_code": fixed_code,
            "rag_hits": rec.get("rag_hits", []), "trajectory": rec.get("trajectory", []),
        }
        sess["result"] = result
        sess["last_code"] = fixed_code
        sess["history"].append("用户：%s → 结果：%s（%s，%d 步）" % (
            user_msg or "修复任务 %s" % task_id,
            "成功" if result["success"] else "未通过",
            result["stop_reason"], result["steps"]))
        sess["state"] = "done"
    except Exception as e:  # 单次运行失败不影响服务
        sess["state"] = "error"
        sess["error"] = repr(e)


class Handler(BaseHTTPRequestHandler):
    server_version = "RAGCodeAgent/1.0"

    def log_message(self, fmt, *args):
        sys.stdout.write("[web] " + fmt % args + "\n")

    # ---------- 响应工具 ----------
    def send_json(self, obj, code=200):
        data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def send_file(self, path, ctype):
        if not os.path.exists(path):
            self.send_json({"error": "not found"}, 404)
            return
        data = open(path, "rb").read()
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def read_json(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n <= 0:
            return {}
        return json.loads(self.rfile.read(n).decode("utf-8"))

    # ---------- GET ----------
    def do_GET(self):
        u = urlparse(self.path)
        path = u.path
        qs = parse_qs(u.query)
        if path == "/" or path == "/index.html":
            self.send_file(os.path.join(STATIC_DIR, "index.html"), "text/html; charset=utf-8")
            return
        if path == "/api/meta":
            self.send_json({"model": MODEL, "tasks": list_tasks()})
            return
        if path == "/api/task":
            tid = (qs.get("id") or [""])[0]
            d = os.path.join(TASKS_DIR, tid)
            if not os.path.isdir(d):
                self.send_json({"error": "任务不存在"}, 404)
                return
            self.send_json({
                "id": tid, "name": META.get(tid, {}).get("name", tid),
                "level": META.get(tid, {}).get("level", ""),
                "source": META.get(tid, {}).get("source", ""),
                "readme": read_brief(d),
                "buggy": open(os.path.join(d, "buggy.py"), encoding="utf-8").read(),
            })
            return
        if path == "/api/status":
            sid = (qs.get("sid") or [""])[0]
            sess = SESSIONS.get(sid)
            if not sess:
                self.send_json({"error": "会话不存在"}, 404)
                return
            agent = sess.get("agent")
            pc = sess.get("pending_confirm")
            self.send_json({
                "sid": sid, "state": sess["state"],
                "traj": (agent.traj if agent else []),
                "rag_hits": (agent.rag_hits if agent else []),
                "pending_confirm": ({"path": pc["path"], "content": pc["content"]} if pc else None),
                "carried": sess.get("carried"),
                "result": sess.get("result"), "error": sess.get("error"),
            })
            return
        if path == "/api/eval":
            p = os.path.join(RESULTS_DIR, "metrics.json")
            data = json.load(open(p, encoding="utf-8")) if os.path.exists(p) else None
            figs = []
            if os.path.isdir(FIGURES_DIR):
                figs = sorted(f for f in os.listdir(FIGURES_DIR) if f.endswith(".png"))
            self.send_json({"metrics": data, "figures": figs})
            return
        if path.startswith("/figures/"):
            name = os.path.basename(path)
            self.send_file(os.path.join(FIGURES_DIR, name), "image/png")
            return
        self.send_json({"error": "not found"}, 404)

    # ---------- POST ----------
    def do_POST(self):
        u = urlparse(self.path)
        body = self.read_json()
        if u.path == "/api/rag":
            hits = KB.search(body.get("query", ""), top_k=int(body.get("top_k", 3)))
            self.send_json({"hits": hits})
            return
        if u.path == "/api/run":
            task_id = body.get("task_id")
            if not task_id or not os.path.isdir(os.path.join(TASKS_DIR, task_id)):
                self.send_json({"error": "任务不存在"}, 400)
                return
            sid = uuid.uuid4().hex[:8]
            use_rag = bool(body.get("use_rag", True))
            confirm_mode = bool(body.get("confirm_mode", True))
            user_msg = (body.get("user_msg") or "").strip()
            # 多轮交互：把上一轮会话的历史与修复后代码带入本轮
            prev = SESSIONS.get(body.get("prev_sid") or "")
            hist = list(prev.get("history", [])) if prev else []
            last_code = prev.get("last_code", "") if prev else ""
            SESSIONS[sid] = {"state": "running", "history": hist, "last_code": last_code,
                             "carried": {"history": len(hist), "code": bool(last_code)},
                             "result": None,
                             "error": None, "agent": None, "pending_confirm": None}
            t = threading.Thread(target=run_session, args=(sid, task_id, use_rag, confirm_mode, user_msg),
                                 daemon=True)
            t.start()
            self.send_json({"sid": sid, "task_id": task_id, "use_rag": use_rag})
            return
        if u.path == "/api/confirm":
            sid = body.get("sid")
            sess = SESSIONS.get(sid)
            if not sess or not sess.get("pending_confirm"):
                self.send_json({"error": "没有待确认的写入"}, 400)
                return
            sess["pending_confirm"]["decision"] = "allow" if body.get("decision") == "allow" else "deny"
            sess["pending_confirm"]["event"].set()
            self.send_json({"ok": True})
            return
        self.send_json({"error": "not found"}, 404)


def main(port=8000):
    os.makedirs(WEB_WORK, exist_ok=True)
    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print("Web 工作台已启动：http://127.0.0.1:%d" % port)
    print("模型：%s ｜ 任务数：%d ｜ 知识库条目：%d" % (MODEL, len(META), len(KB.docs)))
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止")


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8000
    main(port)
