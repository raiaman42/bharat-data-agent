"""Minimal MCP client over stdio: list tools and call them."""
import json
import queue
import re
import subprocess
import threading

from . import config

servers = {}


class Server:
    def __init__(self, name, spec):
        self.name, self.n, self.lock, self.inbox = name, 0, threading.Lock(), queue.Queue()
        self.proc = subprocess.Popen(
            [spec["command"], *spec.get("args", [])], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, text=True, encoding="utf-8", cwd=config.WORKSPACE,
            env={**__import__("os").environ, **spec.get("env", {})})
        threading.Thread(target=self._read, daemon=True).start()
        self.request("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                    "clientInfo": {"name": "bharat-data-agent", "version": "1.0"}})
        self._send({"jsonrpc": "2.0", "method": "notifications/initialized"})
        self.tools = self.request("tools/list", {}).get("tools", [])

    def _read(self):
        for line in self.proc.stdout:
            try:
                self.inbox.put(json.loads(line))
            except ValueError:
                pass
        self.inbox.put(None)

    def _send(self, msg):
        self.proc.stdin.write(json.dumps(msg) + "\n")
        self.proc.stdin.flush()

    def request(self, method, params, timeout=60):
        with self.lock:
            self.n += 1
            self._send({"jsonrpc": "2.0", "id": self.n, "method": method, "params": params})
            while True:
                try:
                    msg = self.inbox.get(timeout=timeout)
                except queue.Empty:
                    raise RuntimeError(f"MCP server {self.name} did not answer")
                if msg is None:
                    raise RuntimeError(f"MCP server {self.name} exited")
                if msg.get("id") == self.n and "method" not in msg:
                    if "error" in msg:
                        raise RuntimeError(msg["error"].get("message", "MCP error"))
                    return msg["result"]


def start():
    for name, spec in (config.settings().get("mcpServers") or {}).items():
        try:
            servers[re.sub(r"\W+", "_", name)] = Server(name, spec)
            print(f"  MCP server {name}: connected")
        except (OSError, RuntimeError, KeyError) as e:
            print(f"  MCP server {name}: failed ({e})")


def stop():
    for s in servers.values():
        s.proc.terminate()


def specs():
    out = []
    for name, s in servers.items():
        for t in s.tools:
            out.append({"type": "function", "function": {
                "name": f"mcp__{name}__{t['name']}", "description": (t.get("description") or "")[:300],
                "parameters": t.get("inputSchema") or {"type": "object", "properties": {}}}})
    return out


def call(full, args):
    _, name, tool = full.split("__", 2)
    r = servers[name].request("tools/call", {"name": tool, "arguments": args})
    text = "\n".join(c.get("text", f"[{c.get('type')}]") for c in r.get("content", []))
    if r.get("isError"):
        raise RuntimeError(text)
    return text
