"""Tests that need no model: python -m unittest discover tests"""
import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

os.environ["BHARAT_WORKSPACE"] = tempfile.mkdtemp()
os.environ["BHARAT_PORT"] = "8790"
os.environ["BHARAT_RECORD"] = "0"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import agent, config, ingest, llm, mcp, server, store, tools  # noqa: E402

tmp = Path(tempfile.mkdtemp())
config.DB, config.SESSIONS, config.SETTINGS = tmp / "t.db", tmp / "s", tmp / "settings.json"
config.SESSIONS.mkdir()
WS = config.WORKSPACE


def fake_embed(texts):
    return [[1.0 if w in t.lower() else 0.01 for w in ("rice", "jail", "road")] for t in texts]


llm.embed = fake_embed
store.init()
META = {"id": "9ef84268-d588-465a-a308-a864a43d0070", "title": "Rice output", "org": "Ministry", "description": "",
        "url": "https://api.data.gov.in/resource/x", "total": 3, "updated": ""}
ROWS = [{"s": "Total", "v": "30"}, {"s": "Bihar", "v": "1,0"}, {"s": "Assam", "v": "20"}, {"s": "Goa", "v": "NA"}]


def call(name, **args):
    return {"id": "c", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}


def script(*replies):
    """Replace the model with fixed replies. Returns the messages it was sent."""
    seen, it, lock = [], iter(replies), threading.Lock()

    def chat(messages, tools=None, on_token=None, stop=None, max_tokens=0):
        with lock:
            seen.append([dict(m) for m in messages])
            r = next(it)
        if isinstance(r, str):
            return {"role": "assistant", "content": r}
        return {"role": "assistant", "content": "", "tool_calls": r}
    llm.chat = chat
    return seen


def run(text, mode="ask", decide="once", session=None):
    s, evs = session or agent.Session(), []

    def send(e):
        evs.append(e)
        if e["type"] == "approval":
            r = agent.runs[s.id]
            r.waiting[e["id"]]["decision"] = decide
            r.waiting[e["id"]]["event"].set()
    agent.turn(s, text, mode, send)
    return s, evs


class T(unittest.TestCase):
    def setUp(self):
        store.add_dataset(META, [("s", "State"), ("v", "Max_x0020_Price")], ROWS)
        config.SETTINGS.write_text("{}")

    def test_store(self):
        self.assertEqual(store.query("SELECT state, max_price FROM rice_output ORDER BY max_price DESC")[1][0], ("Assam", 20))
        self.assertIsNone(store.query("SELECT max_price FROM rice_output WHERE state='Goa'")[1][0][0])
        self.assertIn("Rice", store.search('rice "quoted" AND (')[0]["text"])
        self.assertEqual(len(store.datasets()), 1)  # adding twice replaces

    def test_sql_is_read_only(self):
        for sql in ("DELETE FROM rice_output", "DROP TABLE rice_output", "ATTACH '/tmp/x.db' AS x",
                    "PRAGMA writable_schema=1", "INSERT INTO rice_output VALUES(1,2)"):
            with self.assertRaises(Exception, msg=sql):
                store.query(sql)

    def test_totals_are_kept_apart(self):
        self.assertEqual(store.query("SELECT state FROM rice_output ORDER BY max_price DESC")[1][0], ("Assam",))
        self.assertEqual(store.query("SELECT max_price FROM rice_output_totals")[1], [(30,)])
        self.assertEqual(store.split_totals([["Total Sanitation"], ["Total (States)"]]), ([["Total Sanitation"]], [["Total (States)"]]))

    def test_workspace_is_a_boundary(self):
        for p in ("../x", "/etc/passwd", "a/../../x"):
            with self.assertRaises(PermissionError):
                tools.inside(p)
        os.symlink("/etc", WS / "link")
        with self.assertRaises(PermissionError):
            tools.inside("link/passwd")
        (WS / "link").unlink()

    def test_private_addresses_blocked(self):
        for u in ("http://127.0.0.1:8761/", "http://169.254.169.254/", "file:///etc/passwd"):
            with self.assertRaises((PermissionError, ValueError)):
                tools._public(u)

    def test_write_edit_undo(self):
        script([call("write_file", path="a.txt", content="one two")],
               [call("edit_file", path="a.txt", old_string="two", new_string="three")], "ok")
        s, evs = run("go")
        self.assertEqual((WS / "a.txt").read_text(), "one three")
        self.assertEqual(sum(e["type"] == "approval" for e in evs), 2)
        self.assertEqual(agent.undo(s), ["a.txt"])
        self.assertFalse((WS / "a.txt").exists())

    def test_deny_and_modes(self):
        script([call("bash", command="echo hi > b.txt")], "ok")
        run("go", decide="deny")
        self.assertFalse((WS / "b.txt").exists())
        script([call("write_file", path="c.txt", content="x"), call("bash", command="echo hi")], "ok")
        _, evs = run("go", mode="edits")
        self.assertEqual([e["name"] for e in evs if e["type"] == "approval"], ["bash"])
        script([call("write_file", path="d.txt", content="x")], "plan")
        run("go", mode="plan")
        self.assertFalse((WS / "d.txt").exists())

    def test_always_allow_is_per_exact_command(self):
        script([call("bash", command="echo 1")], [call("bash", command="echo 1")][:1] + [call("bash", command="echo 2")], "ok")
        _, evs = run("go", decide="always")
        self.assertEqual(sum(e["type"] == "approval" for e in evs), 2)

    def test_parallel_subagents(self):
        script([call("task", kind="explore", prompt="a"), call("task", kind="explore", prompt="b")], "r1", "r2", "done")
        s, evs = run("go")
        kinds = [e["type"] for e in evs]
        self.assertEqual((kinds.count("agent_start"), kinds.count("agent_end")), (2, 2))
        self.assertEqual(s.messages[-1]["content"], "done")
        self.assertEqual({m["content"] for m in s.history if m["role"] == "tool"}, {"r1", "r2"})

    def test_bad_tool_calls_do_not_crash(self):
        bad = {"id": "c", "type": "function", "function": {"name": "read_file", "arguments": "{oops"}}
        script([bad], [call("nope")], [call("read_file")], "ok")
        self.assertEqual(run("go")[0].messages[-1]["content"], "ok")

    def test_ranking_hint(self):
        seen = script("ok", "ok")
        run("/model Which state had the highest output?")
        run("hello")
        self.assertIn("App note", seen[0][-1]["content"])
        self.assertNotIn("App note", seen[1][-1]["content"])

    def test_invented_figures_are_caught(self):
        q = [call("query_data", sql="SELECT * FROM rice_output WHERE state='Assam'")]
        self.assertEqual(agent.unsupported("20 lakh, 1,234.6 and 2017 [44]; 99", "1234.56 | 20"), ["99"])
        wages = "2014-15 | 143.92\n2018-19 | 179.12"
        self.assertEqual(agent.unsupported("It rose from 143.92 to 179.12, by 35.20 or 24.5%.", wages), [])
        self.assertEqual(agent.unsupported("It rose from 143.92 to 179.12, by 45.20 or 34.5%.", wages), ["45.20", "34.5"])
        self.assertEqual(agent.unsupported("It rose by 35.20.", wages), ["35.20"])  # nothing shows what was subtracted
        script(q, "Assam made 512", "Assam made 20")
        self.assertEqual(run("Assam?")[0].messages[-1]["content"], "Assam made 20")
        script(q, "Assam made 512", "Assam made 512")
        self.assertIn("Check these figures", run("Assam?")[0].messages[-1]["content"])

    def test_citations(self):
        self.assertEqual(agent.fix_citations("a [1], b [4] [Source: 4]", "Source: [3]\n[4] x\nSource: [3]"), "a [3], b [4] [4]")
        script([call("query_data", sql="SELECT * FROM rice_output")], "Assam 20 [7]")
        s, evs = run("Assam?")
        self.assertEqual(s.messages[-1]["content"], "Assam 20 [1]")
        self.assertEqual([x["n"] for x in [e for e in evs if e["type"] == "sources"][-1]["items"]], [1])

    def test_each_dataset_has_its_own_number(self):
        r = agent.Run(agent.Session(), "ask", lambda e: None)
        self.assertEqual([r.cite("A", "u", "x"), r.cite("B", "u", "x"), r.cite("A", "u", "y")], [1, 2, 1])

    def test_instant_answer_skips_the_model(self):
        script()  # any call to the model would fail
        s, evs = run("Which state had the highest rice price?")
        self.assertIn("**Assam**", s.messages[-1]["content"])
        self.assertEqual(s.messages[-1]["sources"][0]["title"], "Rice output")
        self.assertEqual([m["role"] for m in s.history], ["user", "assistant"])

    def test_ranking_from_search_alone_is_rechecked(self):
        seen = script([call("list_datasets", table="rice")], "Bihar is highest",
                      [call("query_data", sql="SELECT * FROM rice_output")], "Assam is highest")
        self.assertEqual(run("Which state is highest?")[0].messages[-1]["content"], "Assam is highest")
        self.assertIn("whole table", seen[2][-1]["content"])

    def test_wrong_table_name_gets_a_suggestion(self):
        r = agent.Run(agent.Session(), "ask", lambda e: None)
        with self.assertRaisesRegex(ValueError, "Did you mean rice_output"):
            tools.query_data(r, {"sql": "SELECT * FROM rice_outputs_total"})
        self.assertIn("All rows", tools.list_datasets(r, {"table": "rice_outputs"}))

    def test_hook_blocks(self):
        config.SETTINGS.write_text(json.dumps({"hooks": {"PreToolUse": [{"matcher": "glob", "command": "echo no; exit 1"}]}}))
        script([call("glob", pattern="*")], "ok")
        _, evs = run("go")
        self.assertIn("Blocked by a hook: no", [e["text"] for e in evs if e["type"] == "tool_result"][0])

    def test_mcp(self):
        srv = tmp / "srv.py"
        srv.write_text('''import json,sys
for l in sys.stdin:
    m=json.loads(l)
    if "id" not in m: continue
    r={"initialize":{},"tools/list":{"tools":[{"name":"add","inputSchema":{"type":"object","properties":{}}}]},
       "tools/call":{"content":[{"type":"text","text":"42"}]}}[m["method"]]
    print(json.dumps({"jsonrpc":"2.0","id":m["id"],"result":r}),flush=True)
''')
        config.SETTINGS.write_text(json.dumps({"mcpServers": {"calc": {"command": sys.executable, "args": [str(srv)]}}}))
        mcp.start()
        script([call("mcp__calc__add")], "ok")
        _, evs = run("go")
        mcp.stop()
        mcp.servers.clear()
        self.assertEqual([e["text"] for e in evs if e["type"] == "tool_result"], ["42"])
        self.assertEqual(sum(e["type"] == "approval" for e in evs), 1)

    def test_compact_and_stop(self):
        h = [{"role": "user", "content": "a"}, {"role": "assistant", "content": "b"}, {"role": "user", "content": "c"}]
        script("summary")
        out = agent.compact(h)
        self.assertIn("summary", out[0]["content"])
        self.assertEqual(out[-1]["content"], "c")
        s = agent.Session()

        def send(e):
            if e["type"] == "approval":
                agent.runs[s.id].cancel()
        script([call("bash", command="echo x")], "never")
        agent.turn(s, "go", "ask", send)
        self.assertEqual(s.messages[-1]["content"], "(stopped)")

    def test_bash_timeout(self):
        r = agent.Run(agent.Session(), "ask", lambda e: None)
        with self.assertRaises(RuntimeError):
            tools.bash(r, {"command": "sleep 20", "timeout": 1})

    def test_ingest_pages(self):
        def page(rid, key, offset, limit):  # the sample key returns 10 rows whatever the limit
            return {"title": "Road", "total": 25, "org": ["X"], "field": [{"id": "n", "name": "N"}],
                    "records": [{"n": i} for i in range(offset, min(offset + 10, 25))]}
        real, ingest._page = ingest._page, page
        ingest.page_url = lambda t: ingest.SITE
        try:
            self.assertEqual(ingest.fetch("https://data.gov.in/x/3b01bcb8-0b14-4abf-b6f2-c1bfd384ba69", "k"), ("Road", 25))
            self.assertEqual(ingest.fetch("3b01bcb8-0b14-4abf-b6f2-c1bfd384ba69", "k", 15)[1], 20)
        finally:
            ingest._page = real
            store.remove_dataset("3b01bcb8-0b14-4abf-b6f2-c1bfd384ba69")

    def test_server_refuses_other_sites(self):
        web = server.serve()
        threading.Thread(target=web.serve_forever, daemon=True).start()
        op = urllib.request.build_opener(urllib.request.ProxyHandler({})).open

        def code(method="GET", path="/api/status", **h):
            try:
                return op(urllib.request.Request("http://127.0.0.1:8790" + path, b"{}" if method == "POST" else None, h, method=method)).status
            except urllib.error.HTTPError as e:
                return e.code
        self.assertEqual(code(), 200)
        self.assertEqual(code(Host="evil.example:8790"), 403)
        self.assertEqual(code("POST", "/api/memory"), 403)
        self.assertEqual(code("POST", "/api/memory", **{"X-App": "1", "Origin": "https://evil.example"}), 403)
        self.assertEqual(code("POST", "/api/memory", **{"X-App": "1", "Origin": "http://127.0.0.1:8790"}), 200)
        self.assertEqual(code("GET", "/api/file?path=../../etc/passwd"), 400)
        web.shutdown()


if __name__ == "__main__":
    unittest.main()
