# -*- coding: utf-8 -*-
"""智能体核心：Agent Loop、工具调用解析、记忆、反思与错误恢复。

在实验四 agent/agent.py 的基础上扩展了三处（其余逻辑保持一致）：
  1. 新增 RAG 开关 use_rag：开启时先用知识库检索相关资料，拼进提示词；
  2. 新增 confirm_cb：write_file 前请求人工确认（Web 端弹窗允许/拒绝）；
  3. self.traj / self.rag_hits 实时保存，供 Web 界面轮询展示执行轨迹。

配置（消融实验的自变量）：
  A 裸模型      use_loop=False                               （基线）
  B 完整无RAG   loop + tools + memory + reflection，无 RAG
  C 完整系统    loop + tools + memory + reflection + RAG
  D 有RAG无反思 loop + tools + memory + RAG，关闭反思
"""
import json
import os
import re
import shutil
import time

from .tools import FINAL_ACTION, Tools, ToolError, USAGE, tool_schema_text

# ---------------------------------------------------------------- 提示词
TASK_BRIEF_TMPL = """【任务说明】
{brief}

【工作区文件】
- buggy.py：待修复源码（函数上方 docstring 描述了期望行为）
- test_solution.py：单元测试，你不能读取它的内容，也不能修改它
"""

SYSTEM_A = """你是一个 Python 代码修复助手。
给定带缺陷的源码和任务说明，请你一次性输出修复后的完整源码。
要求：只输出一个 ```python 代码块，代码块内是完整的 buggy.py 文件内容；不要输出任何解释文字。
"""

SYSTEM_TOOLS = """你是一个代码修复智能体，运行在"思考—行动—观察"的循环中。
你只能通过工具与工作区交互，**看不到也读不到单元测试的源码**。

可用工具（参数名必须与下面完全一致）：
{tools}

每一轮你必须只输出**一个** JSON 对象，不要输出任何其它文字，格式严格如下：
{{"thought": "你的推理过程", "action": "工具名", "args": {{"参数名": "参数值"}}}}

规则：
1. 参数名必须照抄上面的定义：读文件用 path，写文件用 path + content；
2. 修改代码必须用 write_file，content 必须是修复后的**完整文件内容**（不是片段）；
3. content 是 JSON 字符串：代码里的双引号必须写成 \\" ，换行必须写成 \\n ，
   否则工具调用无法解析；文档字符串可以改用单引号以避免转义；
4. 不允许读取或修改 test_solution.py；
5. 建议顺序：read_file 看源码 → write_file 改代码 → run_tests 验证；
6. 不要重复上一步已经做过的调用：已经读到源码就改代码，已经改完代码就运行测试；
7. 当 run_tests 显示测试全部通过时，调用 {final}(summary) 结束任务。
"""

REFLECT_PROMPT = """上一步运行测试没有全部通过。请先做**失败原因分析**：
指出最可能的错误原因，以及下一步准备怎么改。
要求：只输出 3 句话以内的纯文本分析，**不要输出 JSON，不要输出代码，不要调用任何工具**。
注意：你看不到测试源码，只能依据 buggy.py 的 docstring 和上面的错误摘要推理，
不要臆测测试里的具体断言内容。"""

REFLECT_RETRY_HINT = """上一次的修改没有让测试结果变好（通过数没有增加）。
请换一个思路重新分析原因，并给出与上次不同的修改方案。"""

AFTER_REFLECT = """分析已记录。现在请根据上面的分析，调用 write_file 修改 buggy.py（content 写完整文件内容）。"""

OBS_TMPL = """工具 {action} 的执行结果：
{obs}"""

STATE_TMPL = """【当前是第 {round} 轮】
【当前环境状态】
buggy.py 的当前内容：
```python
{code}```

【上一步工具结果】
{obs}"""

NO_OBS_TMPL = """这是第 1 轮，你还没有任何观察结果。
请先调用 read_file 读取 buggy.py。"""

PARSE_ERR_TMPL = """你的上一条输出无法解析为合法的工具调用：{err}
请严格按 JSON 格式重新输出一个工具调用。"""


# ---------------------------------------------------------------- 配置
class AgentConfig:
    def __init__(self, name, use_loop, use_tools, use_memory, use_reflection,
                 use_rag=False, max_steps=10, max_writes=4, no_improve_limit=2):
        self.name = name
        self.use_loop = use_loop
        self.use_tools = use_tools
        self.use_memory = use_memory
        self.use_reflection = use_reflection
        self.use_rag = use_rag
        self.max_steps = max_steps
        self.max_writes = max_writes
        self.no_improve_limit = no_improve_limit


CONFIG_A = AgentConfig("A", use_loop=False, use_tools=False, use_memory=False,
                       use_reflection=False, use_rag=False)
CONFIG_B = AgentConfig("B", use_loop=True, use_tools=True, use_memory=True,
                       use_reflection=True, use_rag=False)
CONFIG_C = AgentConfig("C", use_loop=True, use_tools=True, use_memory=True,
                       use_reflection=True, use_rag=True)
CONFIG_D = AgentConfig("D", use_loop=True, use_tools=True, use_memory=True,
                       use_reflection=False, use_rag=True)
CONFIGS = {"A": CONFIG_A, "B": CONFIG_B, "C": CONFIG_C, "D": CONFIG_D}


# ---------------------------------------------------------------- 解析
def _scan(s, start):
    depth = 0
    in_str = False
    esc = False
    for i in range(start, len(s)):
        ch = s[i]
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return 0, False, i
    return depth, in_str, -1


def extract_json(text):
    """从模型输出里取出第一个完整的 JSON 对象（两级解析，不做工具名匹配）。"""
    if not text:
        return None, False
    s = text.strip()
    s = re.sub(r"^```(?:json)?\s*", "", s)
    s = re.sub(r"\s*```$", "", s)
    try:
        obj = json.loads(s)
        if isinstance(obj, dict):
            return obj, False
    except json.JSONDecodeError:
        pass
    start = s.find("{")
    while start != -1:
        depth, in_str, end = _scan(s, start)
        if end != -1:
            try:
                obj = json.loads(s[start:end + 1])
                if isinstance(obj, dict):
                    return obj, False
            except json.JSONDecodeError:
                pass
        if depth > 0 or in_str:
            tail = s[start:]
            if in_str:
                tail += '"'
            tail += "}" * max(depth, 0)
            try:
                obj = json.loads(tail)
                if isinstance(obj, dict):
                    return obj, True
            except json.JSONDecodeError:
                pass
        start = s.find("{", start + 1)
    return None, False


def validate_action(obj):
    if not isinstance(obj, dict):
        return False, "输出不是 JSON 对象", None
    action = obj.get("action")
    if not isinstance(action, str) or not action.strip():
        return False, "缺少字符串字段 action", None
    action = action.strip()
    args = obj.get("args", {})
    if args is None:
        args = {}
    if not isinstance(args, dict):
        return False, "字段 args 必须是对象", None
    if action == FINAL_ACTION:
        return True, None, {"action": action, "args": {"summary": str(args.get("summary", ""))}}
    if action == "read_file":
        if not isinstance(args.get("path"), str):
            return False, "read_file 缺少字符串参数 path。正确用法：%s" % USAGE["read_file"], None
    elif action == "write_file":
        if not isinstance(args.get("path"), str):
            return False, "write_file 缺少字符串参数 path。正确用法：%s" % USAGE["write_file"], None
        if not isinstance(args.get("content"), str) or not args["content"].strip():
            return False, "write_file 缺少非空字符串参数 content。正确用法：%s" % USAGE["write_file"], None
    elif action == "run_tests":
        pass
    else:
        return False, "未知工具：%s。可用工具：read_file / write_file / run_tests / %s" % (
            action, FINAL_ACTION), None
    return True, None, {"action": action, "args": args}


def extract_code(text):
    if not text:
        return None
    m = re.search(r"```(?:python)?\s*\n(.*?)```", text, re.S)
    code = m.group(1) if m else text
    code = code.strip("\n")
    return code if code.strip() else None


def _clean_reflection(text):
    s = (text or "").strip()
    obj, _ = extract_json(s)
    if isinstance(obj, dict):
        for k in ("analysis", "thought", "summary", "reason"):
            v = obj.get(k)
            if isinstance(v, str) and v.strip():
                return v.strip()
    return s


# ---------------------------------------------------------------- 智能体
class RepairAgent:
    def __init__(self, llm, tools, config, rag=None, confirm_cb=None):
        self.llm = llm
        self.tools = tools
        self.cfg = config
        self.rag = rag
        self.confirm_cb = confirm_cb   # 返回 True 允许写入；None 表示自动允许
        self.traj = []
        self.rag_hits = []
        self.tool_log = []             # 每次工具调用的摘要（供 Web 展示）

    def run(self, task_id, brief):
        t0 = time.time()
        self.traj = []
        self.rag_hits = []
        self.tool_log = []
        if not self.cfg.use_loop:
            rec = self._run_bare(brief)
        else:
            rec = self._run_loop(brief)
        rec["task"] = task_id
        rec["config"] = self.cfg.name
        rec["wall_time"] = round(time.time() - t0, 2)
        rec["prompt_tokens"] = self.llm.total_prompt_tokens
        rec["completion_tokens"] = self.llm.total_completion_tokens
        rec["total_tokens"] = self.llm.total_prompt_tokens + self.llm.total_completion_tokens
        rec["llm_calls"] = self.llm.total_calls
        attempts = rec["tool_attempts"]
        rec["tool_accuracy"] = round(rec["valid_tool_calls"] / attempts, 4) if attempts else None
        rec["rag_hits"] = self.rag_hits
        rec["rag_used"] = bool(self.cfg.use_rag and self.rag_hits)
        return rec

    def _run_bare(self, brief):
        src = self.tools.read_file("buggy.py")
        user = TASK_BRIEF_TMPL.format(brief=brief) + "\n【带缺陷源码 buggy.py】\n```python\n" + \
            src.get("content", "") + "\n```\n"
        out = self.llm.chat([{"role": "system", "content": SYSTEM_A},
                             {"role": "user", "content": user}])
        traj = [{"step": 1, "kind": "bare_answer", "raw": out["text"],
                 "prompt_tokens": out["prompt_tokens"],
                 "completion_tokens": out["completion_tokens"],
                 "latency": out["latency"]}]
        self.traj = traj
        code = extract_code(out["text"])
        if code is None:
            obs = {"ok": False, "error": "模型没有输出代码"}
        else:
            self.tools.write_file("buggy.py", code)
            obs = self.tools.run_tests()
        traj.append({"step": 1, "kind": "observation", "action": "run_tests", "obs": obs})
        return {
            "success": bool(obs.get("all_passed")),
            "steps": 1,
            "stop_reason": "一次性输出",
            "tool_attempts": 0,
            "valid_tool_calls": 0,
            "repaired_calls": 0,
            "first_test_failed": not obs.get("all_passed"),
            "recovered": False,
            "trajectory": traj,
            "final_tests": obs,
            "format_ok": code is not None,
        }

    def _run_loop(self, brief):
        cfg = self.cfg
        system = SYSTEM_TOOLS.format(tools=tool_schema_text(), final=FINAL_ACTION)

        # ---- RAG：从知识库检索与当前任务相关的排错经验，拼进首条用户消息 ----
        rag_text = ""
        if cfg.use_rag and self.rag is not None:
            self.rag_hits = self.rag.search(_rag_query(brief), top_k=3)
            rag_text = self.rag.format_context(self.rag_hits)

        base = [{"role": "system", "content": system},
                {"role": "user", "content": TASK_BRIEF_TMPL.format(brief=brief) + rag_text}]
        memory = list(base) if cfg.use_memory else None

        traj = []
        self.traj = traj
        steps = 0
        tool_attempts = 0
        valid_calls = 0
        repaired_calls = 0
        writes = 0
        first_test_failed = None
        recovered = False
        needs_reflection = False
        best_passed = -1
        no_improve = 0
        retest_streak = 0
        writes_since_test = 0
        repeat_streak = 0
        last_signature = None
        stop_reason = "达到最大步数"
        last_obs_msg = None
        success = False
        final_obs = None

        while steps < cfg.max_steps:
            if cfg.use_reflection and needs_reflection:
                prompt = REFLECT_PROMPT
                if no_improve >= 1:
                    prompt = REFLECT_RETRY_HINT + "\n" + REFLECT_PROMPT
                msgs = (memory if cfg.use_memory else base) + \
                    [{"role": "user", "content": prompt}]
                out = self.llm.chat(msgs)
                steps += 1
                analysis = _clean_reflection(out["text"])
                traj.append({"step": steps, "kind": "reflection", "raw": analysis,
                             "prompt_tokens": out["prompt_tokens"],
                             "completion_tokens": out["completion_tokens"],
                             "latency": out["latency"]})
                if cfg.use_memory:
                    memory.append({"role": "assistant", "content": analysis})
                    memory.append({"role": "user", "content": AFTER_REFLECT})
                needs_reflection = False
                continue

            if cfg.use_memory:
                msgs = list(memory)
            else:
                msgs = list(base)
                if last_obs_msg:
                    code = self.tools.read_file("buggy.py").get("content", "")
                    msgs.append({"role": "user", "content": STATE_TMPL.format(
                        round=steps + 1, code=code, obs=last_obs_msg)})
                else:
                    msgs.append({"role": "user", "content": NO_OBS_TMPL})

            out = self.llm.chat(msgs)
            steps += 1
            raw = out["text"]
            traj.append({"step": steps, "kind": "decision", "raw": raw,
                         "prompt_tokens": out["prompt_tokens"],
                         "completion_tokens": out["completion_tokens"],
                         "latency": out["latency"]})

            obj, repaired = extract_json(raw)
            ok, err, act = validate_action(obj)
            traj[-1]["repaired"] = repaired
            if repaired:
                repaired_calls += 1
            if ok and act["action"] == FINAL_ACTION:
                valid_calls += 1
                tool_attempts += 1
                if cfg.use_memory:
                    memory.append({"role": "assistant", "content": raw})
                stop_reason = "模型输出最终答案"
                traj.append({"step": steps, "kind": "final", "action": FINAL_ACTION,
                             "args": act["args"]})
                break

            tool_attempts += 1
            if not ok:
                obs = {"ok": False, "error": err}
                traj.append({"step": steps, "kind": "observation", "action": None, "obs": obs})
                obs_msg = PARSE_ERR_TMPL.format(err=err)
                if cfg.use_memory:
                    memory.append({"role": "assistant", "content": raw})
                    memory.append({"role": "user", "content": obs_msg})
                else:
                    last_obs_msg = obs_msg
                continue

            try:
                obs = self._exec(act)
                valid_calls += 1
            except ToolError as e:
                obs = {"ok": False, "error": str(e)}
            traj.append({"step": steps, "kind": "observation", "action": act["action"],
                         "args": act["args"], "obs": obs})
            self.tool_log.append({"step": steps, "action": act["action"],
                                  "ok": bool(obs.get("ok")), "error": obs.get("error")})
            obs_msg = OBS_TMPL.format(action=act["action"],
                                      obs=json.dumps(obs, ensure_ascii=False))
            if cfg.use_memory:
                memory.append({"role": "assistant", "content": raw})
                memory.append({"role": "user", "content": obs_msg})
            else:
                last_obs_msg = obs_msg

            if cfg.use_reflection:
                sig = json.dumps([act["action"], act["args"]], ensure_ascii=False, sort_keys=True)
                if sig == last_signature and not obs.get("ok"):
                    repeat_streak += 1
                else:
                    repeat_streak = 0
                last_signature = sig
                if repeat_streak >= 2:
                    stop_reason = "连续 %d 次重复同一无效调用，判定为无效循环，终止" % (repeat_streak + 1)
                    break

            if act["action"] == "write_file" and obs.get("ok"):
                writes += 1
                writes_since_test += 1
            if act["action"] == "run_tests" and obs.get("ok"):
                final_obs = obs
                passed_now = obs.get("passed", 0)
                if obs.get("all_passed"):
                    success = True
                    if first_test_failed:
                        recovered = True
                    stop_reason = "测试全部通过"
                    break
                if first_test_failed is None:
                    first_test_failed = True
                if cfg.use_reflection:
                    needs_reflection = True
                    if writes_since_test == 0:
                        retest_streak += 1
                        if retest_streak >= 2:
                            stop_reason = "连续 %d 次运行测试但期间没有修改代码，终止" % (retest_streak + 1)
                            break
                        continue
                    retest_streak = 0
                    writes_since_test = 0
                    if passed_now > best_passed:
                        best_passed = passed_now
                        no_improve = 0
                    else:
                        no_improve += 1
                    if no_improve >= cfg.no_improve_limit:
                        stop_reason = "连续 %d 次修改后仍失败且无改进，终止" % no_improve
                        break
                    if writes >= cfg.max_writes:
                        stop_reason = "达到重试上限（%d 次修改）" % cfg.max_writes
                        break

        if final_obs is None:
            final_obs = self.tools.run_tests()
            traj.append({"step": steps, "kind": "observation", "action": "run_tests",
                         "obs": final_obs, "note": "收尾验证"})
            if final_obs.get("all_passed"):
                success = True
                if first_test_failed:
                    recovered = True
                stop_reason = "收尾验证通过"
            elif first_test_failed is None:
                first_test_failed = True

        return {
            "success": bool(success),
            "steps": steps,
            "stop_reason": stop_reason,
            "tool_attempts": tool_attempts,
            "valid_tool_calls": valid_calls,
            "repaired_calls": repaired_calls,
            "write_count": writes,
            "first_test_failed": bool(first_test_failed),
            "recovered": bool(recovered),
            "trajectory": traj,
            "final_tests": final_obs,
        }

    def _exec(self, act):
        name, args = act["action"], act["args"]
        if name == "read_file":
            return self.tools.read_file(args["path"])
        if name == "write_file":
            if self.confirm_cb is not None:
                allowed = self.confirm_cb(args)
                if not allowed:
                    return {"ok": False,
                            "error": "用户拒绝了本次写入。请重新分析问题，必要时换一种修改方案。"}
            return self.tools.write_file(args["path"], args["content"])
        if name == "run_tests":
            return self.tools.run_tests()
        raise ToolError("未知工具：%s" % name)


# ---------------------------------------------------------------- 工作区
def prepare_workspace(task_dir, dest):
    """把任务目录复制成一个独立工作区，保证原始任务集不被污染。"""
    if os.path.exists(dest):
        shutil.rmtree(dest)
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    shutil.copytree(task_dir, dest)
    for junk in ("__pycache__", ".pytest_cache"):
        p = os.path.join(dest, junk)
        if os.path.isdir(p):
            shutil.rmtree(p)
    return dest


def read_brief(task_dir):
    with open(os.path.join(task_dir, "README.md"), "r", encoding="utf-8") as f:
        return f.read()


def _rag_query(brief):
    """检索词只取「任务标题 + 函数说明」，避免“约束”段落里的通用词干扰排序。"""
    head = brief.splitlines()[0] if brief.splitlines() else ""
    if "## 函数说明" in brief:
        doc = brief.split("## 函数说明", 1)[1].split("## 约束", 1)[0]
        return head + "\n" + doc
    return brief[:800]
