# -*- coding: utf-8 -*-
"""模型客户端：封装 Ollama 的 /api/chat 接口。

三组配置（A/B/C）共用这一个客户端，保证模型名称、版本、温度、随机种子逐字一致，
唯一的差异在智能体机制层面。客户端只负责"发消息、拿回复、记 token"，不含任何
与任务答案相关的内容。
"""
import json
import time
import urllib.error
import urllib.request

DEFAULT_HOST = "http://127.0.0.1:11434"


class LLMError(RuntimeError):
    """模型调用失败（网络、HTTP 状态或返回体异常）。"""


class OllamaClient:
    def __init__(self, model, temperature=0.2, seed=42, host=DEFAULT_HOST,
                 num_predict=1024, num_ctx=4096, timeout=180):
        self.model = model
        self.temperature = temperature
        self.seed = seed
        self.host = host.rstrip("/")
        self.num_predict = num_predict
        self.num_ctx = num_ctx
        self.timeout = timeout
        # 累计用量，供运行治理统计
        self.total_prompt_tokens = 0
        self.total_completion_tokens = 0
        self.total_calls = 0
        self.total_latency = 0.0

    # ---------- 基础调用 ----------
    def chat(self, messages):
        """发送一轮对话，返回 dict(text / prompt_tokens / completion_tokens / latency)。"""
        payload = {
            "model": self.model,
            "messages": messages,
            "stream": False,
            "options": {
                "temperature": self.temperature,
                "seed": self.seed,
                "num_predict": self.num_predict,
                "num_ctx": self.num_ctx,
            },
        }
        req = urllib.request.Request(
            self.host + "/api/chat",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        t0 = time.time()
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                body = json.loads(resp.read().decode("utf-8"))
        except urllib.error.URLError as e:
            raise LLMError("调用 Ollama 失败：%s（请确认已执行 ollama serve）" % e)
        except json.JSONDecodeError as e:
            raise LLMError("Ollama 返回体不是合法 JSON：%s" % e)
        latency = time.time() - t0

        text = body.get("message", {}).get("content", "")
        pt = int(body.get("prompt_eval_count") or 0)
        ct = int(body.get("eval_count") or 0)
        self.total_prompt_tokens += pt
        self.total_completion_tokens += ct
        self.total_calls += 1
        self.total_latency += latency
        return {"text": text, "prompt_tokens": pt, "completion_tokens": ct,
                "latency": round(latency, 3)}

    # ---------- 环境自检 ----------
    def ping(self):
        """环境验证：列出本地模型并做一次最小调用，返回可读文本。"""
        with urllib.request.urlopen(self.host + "/api/tags", timeout=15) as resp:
            tags = json.loads(resp.read().decode("utf-8"))
        names = [m.get("name") for m in tags.get("models", [])]
        out = self.chat([{"role": "user", "content": "只回复两个字：就绪"}])
        return {
            "models": names,
            "reply": out["text"].strip(),
            "prompt_tokens": out["prompt_tokens"],
            "completion_tokens": out["completion_tokens"],
            "latency": out["latency"],
        }

    def model_info(self):
        """记录模型版本信息（参数量、量化、上下文长度），写入实验记录。"""
        with urllib.request.urlopen(self.host + "/api/tags", timeout=15) as resp:
            tags = json.loads(resp.read().decode("utf-8"))
        for m in tags.get("models", []):
            if m.get("name") == self.model:
                d = m.get("details", {})
                return {
                    "name": m.get("name"),
                    "digest": (m.get("digest") or "")[:16],
                    "size_bytes": m.get("size"),
                    "parameter_size": d.get("parameter_size"),
                    "quantization": d.get("quantization_level"),
                    "family": d.get("family"),
                    "context_length": d.get("context_length"),
                }
        return {"name": self.model}
