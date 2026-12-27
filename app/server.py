"""Local web server. Listens on 127.0.0.1 only and refuses requests from other sites."""
import json
import queue
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import agent, config, ingest, misses, quick, store, tools

INDEX = config.ROOT / "app" / "static" / "index.html"


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def reply(self, body, code=200, kind="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def handle_any(self, method):
        try:
            u = urllib.parse.urlsplit(self.path)
            n = int(self.headers.get("Content-Length") or 0)
            if n > 5_000_000:
                self.close_connection = True
                return self.reply({"error": "Too large"}, 413)
            raw = self.rfile.read(n)
            # Host stops DNS rebinding; Origin and X-App stop other sites from driving the agent.
            hosts = {f"{h}:{config.PORT}" for h in ("127.0.0.1", "localhost")}
            origin = self.headers.get("Origin")
            if self.headers.get("Host") not in hosts or (origin and origin.split("://")[-1] not in hosts):
                return self.reply({"error": "Forbidden"}, 403)
            if method != "GET" and self.headers.get("X-App") != "1":
                return self.reply({"error": "Forbidden"}, 403)
            q = dict(urllib.parse.parse_qsl(u.query))
            self.route(method, u.path, q, json.loads(raw) if raw else {})
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True
        except (KeyError, FileNotFoundError) as e:
            self.reply({"error": f"Not found: {e}"}, 404)
        except Exception as e:
            self.reply({"error": str(e)}, 400)

    def do_GET(self):
        self.handle_any("GET")

    def do_POST(self):
        self.handle_any("POST")

    def do_DELETE(self):
        self.handle_any("DELETE")

    def route(self, method, path, q, body):
        parts = path.strip("/").split("/")
        if method == "GET" and path == "/":
            return self.reply(INDEX.read_bytes(), kind="text/html")
        if parts[0] != "api":
            raise KeyError(path)
        name, arg = parts[1] if len(parts) > 1 else "", parts[2] if len(parts) > 2 else None
        fn = getattr(self, f"{method.lower()}_{name}", None)
        if not fn:
            raise KeyError(path)
        out = fn(arg, q, body)
        if out is not None:
            self.reply(out)

    def get_status(self, arg, q, body):
        keys = ("id", "title", "org", "rows", "total", "url", "fetched_at")
        return {**config.state, "workspace": str(config.WORKSPACE), "has_key": bool(config.api_key()),
                "datasets": [{k: d[k] for k in keys} for d in store.datasets()],
                "examples": quick.examples(),
                "commands": [{"name": k, "description": v} for k, v in agent.commands().items()]}

    def get_sessions(self, arg, q, body):
        if not arg:
            return agent.sessions()
        s = agent.Session.load(arg)
        return {"id": s.id, "title": s.title, "messages": s.messages}

    def delete_sessions(self, arg, q, body):
        s = agent.Session.load(arg)
        if s.id in agent.runs:
            raise RuntimeError("Stop this chat before you delete it.")
        s.path.unlink()
        return {"ok": True}

    def post_chat(self, arg, q, body):
        if not config.state["ready"]:
            raise RuntimeError("The model is still loading.")
        text = str(body.get("message") or "").strip()
        if not text:
            raise ValueError("The message is empty.")
        mode = body.get("mode") if body.get("mode") in ("ask", "plan", "edits") else "ask"
        s = agent.Session.load(body["session_id"]) if body.get("session_id") else agent.Session()
        if s.id in agent.runs:
            raise RuntimeError("This chat is still answering.")
        events = queue.Queue()
        threading.Thread(target=agent.turn, args=(s, text, mode, events.put), daemon=True).start()
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True
        try:
            while True:
                try:
                    ev = events.get(timeout=15)
                except queue.Empty:
                    self.wfile.write(b": waiting\n\n")
                    self.wfile.flush()
                    continue
                self.wfile.write(b"data: " + json.dumps(ev).encode() + b"\n\n")
                self.wfile.flush()
                if ev["type"] == "done":
                    return
        except OSError:  # the browser went away, so nobody can approve or stop this run
            if s.id in agent.runs:
                agent.runs[s.id].cancel()

    def post_approve(self, arg, q, body):
        for r in list(agent.runs.values()):
            w = r.waiting.get(body["id"])
            if w and (not body.get("session_id") or body["session_id"] == r.session.id):
                w["decision"] = body["decision"] if body["decision"] in ("once", "always") else "deny"
                w["event"].set()
                return {"ok": True}
        raise KeyError("that request is no longer waiting")

    def post_feedback(self, arg, q, body):
        return {"ok": misses.record(str(body.get("question") or ""), "not helpful", str(body.get("answer") or ""))}

    def get_misses(self, arg, q, body):
        keys = ("key", "question", "answer", "reasons", "source", "count", "first", "last", "status", "note")
        return [{k: r[k] for k in keys} for r in misses.export()]

    def post_misses(self, arg, q, body):
        status = body.get("status")
        if status not in ("skipped", "open"):  # only a tested fix marks a question as fixed
            raise ValueError("A question can be skipped or opened again.")
        return {"ok": bool(misses.close(str(arg), status, "by the owner" if status == "skipped" else ""))}

    def post_stop(self, arg, q, body):
        r = agent.runs.get(body.get("session_id"))
        if r:
            r.cancel()
        return {"ok": bool(r)}

    def post_undo(self, arg, q, body):
        s = agent.Session.load(body["session_id"])
        if s.id in agent.runs:
            raise RuntimeError("Stop this chat first.")
        return {"restored": agent.undo(s)}

    def post_datasets(self, arg, q, body):
        title, rows = ingest.fetch(str(body.get("resource_id") or ""))
        return {"ok": True, "title": title, "rows": rows}

    def delete_datasets(self, arg, q, body):
        store.remove_dataset(arg)
        return {"ok": True}

    def post_settings(self, arg, q, body):
        if "site" in body:  # the public site whose failed questions this app collects
            site, token = str(body["site"]).strip().rstrip("/"), str(body.get("site_token") or "").strip()
            if site and not (site.startswith("https://") and len(token) >= 24):
                raise ValueError("Give the site's https:// address and its full owner token.")
            config.save_secrets(site=site, site_token=token)
            return {"ok": True, "new": misses.collect()}
        config.save_api_key(str(body.get("api_key") or ""))
        return {"ok": True}

    def get_files(self, arg, q, body):
        return [{"path": tools.rel(p), "size": p.stat().st_size} for p in tools.files()][:500]

    def get_file(self, arg, q, body):
        return {"path": q["path"], "content": tools.inside(q["path"]).read_text("utf-8", "replace")[:200_000]}

    def get_memory(self, arg, q, body):
        p = config.WORKSPACE / "MEMORY.md"
        return {"content": p.read_text("utf-8", "replace") if p.exists() else ""}

    def post_memory(self, arg, q, body):
        (config.WORKSPACE / "MEMORY.md").write_text(str(body.get("content") or ""), "utf-8")
        return {"ok": True}


def serve():
    ThreadingHTTPServer.daemon_threads = True
    return ThreadingHTTPServer((config.HOST, config.PORT), Handler)
