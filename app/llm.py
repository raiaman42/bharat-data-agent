"""Client for the two local llama.cpp servers (chat and embeddings)."""
import json
import math
import urllib.error
import urllib.request

from . import config

_open = urllib.request.build_opener(urllib.request.ProxyHandler({})).open


class Stopped(Exception):
    pass


def _post(port, path, body, timeout):
    req = urllib.request.Request(
        f"http://127.0.0.1:{port}{path}", json.dumps(body).encode(),
        {"Content-Type": "application/json", "Authorization": f"Bearer {config.MODEL_KEY}"})
    try:
        return _open(req, timeout=timeout)
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"model server error {e.code}: {e.read().decode('utf-8', 'replace')[:400]}")


def healthy(port):
    try:
        with _open(f"http://127.0.0.1:{port}/health", timeout=2) as r:
            return r.status == 200
    except OSError:
        return False


def embed(texts):
    """Unit-length vectors, in the order of texts."""
    out = []
    for i in range(0, len(texts), 32):
        # MiniLM reads at most 256 tokens or so; the rest would be ignored anyway.
        batch = [t[:900] for t in texts[i:i + 32]]
        with _post(config.EMBED_PORT, "/v1/embeddings", {"input": batch}, 300) as r:
            data = sorted(json.load(r)["data"], key=lambda d: d["index"])
        for d in data:
            v = d["embedding"]
            n = math.sqrt(sum(x * x for x in v)) or 1.0
            out.append([x / n for x in v])
    return out


def chat(messages, tools=None, on_token=None, stop=None, max_tokens=1500):
    """Stream one reply. Returns an assistant message in OpenAI format."""
    body = {"messages": messages, "stream": True, "temperature": 0.2, "top_p": 0.9,
            "max_tokens": max_tokens, "cache_prompt": True,
            "chat_template_kwargs": {"enable_thinking": False}}
    if tools:
        body["tools"] = tools
        body["parallel_tool_calls"] = True
    text, calls = [], {}
    with _post(config.CHAT_PORT, "/v1/chat/completions", body, 900) as r:
        for raw in r:
            if stop is not None and stop.is_set():
                raise Stopped()
            line = raw.decode("utf-8", "replace").strip()
            if not line.startswith("data:"):
                continue
            line = line[5:].strip()
            if line == "[DONE]":
                break
            ev = json.loads(line)
            if "error" in ev:
                raise RuntimeError(str(ev["error"].get("message", ev["error"])))
            if not ev.get("choices"):
                continue
            delta = ev["choices"][0].get("delta", {})
            if delta.get("content"):
                text.append(delta["content"])
                if on_token:
                    on_token(delta["content"])
            for c in delta.get("tool_calls") or []:
                slot = calls.setdefault(c.get("index", 0), {"id": "", "name": "", "arguments": ""})
                slot["id"] = c.get("id") or slot["id"]
                fn = c.get("function") or {}
                slot["name"] += fn.get("name") or ""
                slot["arguments"] += fn.get("arguments") or ""
    msg = {"role": "assistant", "content": "".join(text)}
    if calls:
        msg["tool_calls"] = [
            {"id": c["id"] or f"call_{i}", "type": "function",
             "function": {"name": c["name"], "arguments": c["arguments"] or "{}"}}
            for i, c in sorted(calls.items())]
    return msg
