#!/usr/bin/env python3
"""Start Bharat Data Agent: python start.py

The first run downloads llama.cpp and the two models (about 2.6 GB). Later runs work offline.
"""
import argparse
import hashlib
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import threading
import time
import urllib.error
import urllib.request
import webbrowser
import zipfile
from pathlib import Path

if sys.version_info < (3, 9):
    sys.exit("Python 3.9 or newer is needed: https://www.python.org/downloads/")

import update  # noqa: E402
from app import agent, config, ingest, llm, mcp, misses, quick, server, store  # noqa: E402

RUNTIME = config.ROOT / "runtime"
MODELS = config.ROOT / "models"
LLAMA = "b12939"
HF = "https://huggingface.co/"
CHAT = {
    "4b": ("Qwen3-4B-Instruct-2507", "unsloth/Qwen3-4B-Instruct-2507-GGUF", "Qwen3-4B-Instruct-2507-Q4_K_M.gguf"),
    "0.6b": ("Qwen3-0.6B", "Qwen/Qwen3-0.6B-GGUF", "Qwen3-0.6B-Q8_0.gguf"),
    "14b": ("Qwen3-14B", "Qwen/Qwen3-14B-GGUF", "Qwen3-14B-Q4_K_M.gguf"),
}
EMBED = ("all-MiniLM-L6-v2", "second-state/All-MiniLM-L6-v2-Embedding-GGUF", "all-MiniLM-L6-v2-Q8_0.gguf")
SHA256 = {
    CHAT["4b"][2]: "3605803b982cb64aead44f6c1b2ae36e3acdb41d8e46c8a94c6533bc4c67e597",
    EMBED[2]: "263215c3cadd6e16740741a7624ab4cbb6c8e777688bd5331ecfbf5681c2f8ed",
}
children = []


def stage(text):
    config.state["stage"] = text
    print("  " + text, flush=True)


def download(url, dest, label):
    """Resumable download. The file gets its final name only when it is complete."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    stage(f"Downloading {label}")
    for attempt in range(6):
        have = part.stat().st_size if part.exists() else 0
        req = urllib.request.Request(url, headers={"User-Agent": "local-rag-app", "Range": f"bytes={have}-"})
        try:
            with urllib.request.urlopen(req, timeout=60) as r, open(part, "ab" if r.status == 206 else "wb") as f:
                have = have if r.status == 206 else 0
                total, shown = have + int(r.headers.get("Content-Length") or 0), 0
                while True:
                    b = r.read(1 << 20)
                    if not b:
                        break
                    f.write(b)
                    have += len(b)
                    if total and time.time() - shown > 1:
                        shown = time.time()
                        config.state["stage"] = f"Downloading {label}: {have * 100 // total}%"
                        print(f"\r  {have / 1e6:,.0f} of {total / 1e6:,.0f} MB ", end="", flush=True)
            print()
            if total and have < total:
                raise OSError("the connection closed early")
            part.replace(dest)
            return dest
        except urllib.error.HTTPError as e:
            if e.code == 416 and part.exists():
                part.unlink()
            elif e.code in (401, 403, 404):
                raise SystemExit(f"Could not download {label}: HTTP {e.code} from {url}")
            err = e
        except OSError as e:
            err = e
        print(f"  Download interrupted ({err}), trying again")
        time.sleep(2 ** attempt)
    raise SystemExit(f"Could not download {label}. Check your connection and run start.py again to resume.")


def llama_server():
    found = os.environ.get("LLAMA_SERVER") or shutil.which("llama-server")
    if found:
        return found
    exe = "llama-server.exe" if os.name == "nt" else "llama-server"
    home = RUNTIME / LLAMA
    hit = next(iter(home.rglob(exe)), None) if home.exists() else None
    if hit:
        return str(hit)
    arch = "arm64" if platform.machine().lower() in ("arm64", "aarch64") else "x64"
    name = {"Darwin": f"macos-{arch}.tar.gz", "Linux": f"ubuntu-{arch}.tar.gz",
            "Windows": f"win-cpu-{arch}.zip"}[platform.system()]
    file = f"llama-{LLAMA}-bin-{name}"
    arc = download(f"https://github.com/ggml-org/llama.cpp/releases/download/{LLAMA}/{file}",
                   RUNTIME / file, "llama.cpp")
    tmp = RUNTIME / (LLAMA + ".tmp")
    shutil.rmtree(tmp, ignore_errors=True)
    if file.endswith(".zip"):
        with zipfile.ZipFile(arc) as z:
            z.extractall(tmp)
    else:
        with tarfile.open(arc) as t:
            t.extractall(tmp, **({"filter": "data"} if hasattr(tarfile, "data_filter") else {}))
    tmp.replace(home)
    arc.unlink()
    return str(next(home.rglob(exe)))


def model(repo, file, label):
    p = MODELS / file
    if p.exists():
        return p
    download(f"{HF}{repo}/resolve/main/{file}", p, label)
    if file in SHA256:
        stage(f"Checking {label}")
        h = hashlib.sha256()
        with open(p, "rb") as f:
            for b in iter(lambda: f.read(1 << 20), b""):
                h.update(b)
        if h.hexdigest() != SHA256[file]:
            p.unlink()
            raise SystemExit(f"The {label} file did not match its checksum and was removed. Run start.py again.")
    return p


def launch(exe, args, port, label):
    if llm.healthy(port):
        raise SystemExit(f"Port {port} is in use. Is the app already running? Or set BHARAT_PORT to another number.")
    log = open(RUNTIME / f"{label}.log", "w")
    p = subprocess.Popen([exe, *map(str, args), "--host", "127.0.0.1", "--port", str(port)],
                         stdout=log, stderr=subprocess.STDOUT,
                         env={**os.environ, "LLAMA_API_KEY": config.MODEL_KEY})
    children.append(p)
    for _ in range(600):
        if p.poll() is not None:
            raise SystemExit(f"The {label} model stopped while loading. See {RUNTIME / (label + '.log')}")
        if llm.healthy(port):
            return
        time.sleep(0.5)
    raise SystemExit(f"The {label} model took too long to load.")


def memory():
    """Bytes of RAM, or 0 when unknown."""
    try:
        if platform.system() == "Darwin":  # some Python builds for macOS lack SC_PHYS_PAGES
            return int(subprocess.check_output(["/usr/sbin/sysctl", "-n", "hw.memsize"]))
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
    except (AttributeError, OSError, ValueError, subprocess.SubprocessError):
        return 0


def tune():
    """Settings for this computer. BHARAT_CTX wins over the memory check."""
    ram, cache = memory(), 2048
    if 0 < ram < 10e9 and "BHARAT_CTX" not in os.environ:
        config.CTX = 8192  # saves about 1.2 GB with the 4B model
        cache = 400
    # The graphics chips in Intel Macs are slower than the processor here and can give garbled text.
    cpu = platform.system() == "Darwin" and platform.machine() == "x86_64"
    return ["--cache-ram", cache] + (["--device", "none"] if cpu else [])  # llama.cpp may otherwise cache up to 8 GB


def boot(opts):
    try:
        extra = tune()
        exe = llama_server()
        emb = model(EMBED[1], EMBED[2], EMBED[0])
        name, repo, file = CHAT[opts.model]
        gguf = model(repo, file, name)
        config.state.update(chat_model=name, embed_model=EMBED[0])
        stage("Loading the search model")
        launch(exe, ["-m", emb, "--embeddings", "--pooling", "mean", "-c", 8192, "-b", 2048, "-ub", 2048, *extra], config.EMBED_PORT, "embed")
        stage(f"Loading {name}")
        launch(exe, ["-m", gguf, "--jinja", "-c", config.CTX, "-np", 2, "-kvu", *extra], config.CHAT_PORT, "chat")
        mcp.start()
        if opts.ingest:
            for rid in opts.ingest:
                try:
                    title, n = ingest.fetch(rid, max_rows=opts.max_rows)
                    print(f"  Loaded {title}: {n} rows")
                except (RuntimeError, ValueError) as e:
                    print(f"  Skipped {rid}: {e}")
        config.state.update(ready=True, stage="Ready")
        update.works()
        print(f"\n  Ready: http://127.0.0.1:{config.PORT}   (Ctrl+C to stop)\n", flush=True)
        quick.tables()
        t = time.time()
        try:
            agent.warm()
            print(f"  Model warmed up in {time.time() - t:.0f} s", flush=True)
        except (OSError, RuntimeError) as e:
            print(f"  Could not warm up the model, so its first answer will be slower: {e}", flush=True)
    except (SystemExit, Exception) as e:
        why = str(e) if isinstance(e, SystemExit) else f"{type(e).__name__}: {e}"
        stage(f"Could not start: {why}")
        if update.state().get("trial"):  # the version installed a moment ago does not start here
            update.undo()
            print("  The previous version is back. Restarting.", flush=True)
            end_children()
            restart()


def end_children():
    for p in children:
        p.terminate()
    for p in children:
        try:
            p.wait(3)
        except subprocess.TimeoutExpired:  # it finishes the current answer before it exits
            p.kill()


def look_after(web, again):
    """Collect the public site's failed questions, and install approved updates when no chat is running."""
    checked = 0
    while True:
        time.sleep(600)
        try:
            misses.collect()
        except Exception as e:  # offline, asleep, or a site that moved
            print(f"  Could not collect questions from the public site: {e}", flush=True)
        if not config.settings().get("auto_update") or time.time() - checked < 3600 or agent.runs or not config.state["ready"]:
            continue
        checked = time.time()
        try:
            if update.automatic():
                while agent.runs:
                    time.sleep(5)
                print("  A new version is installed. Restarting.", flush=True)
                again.set()
                web.shutdown()
                return
        except Exception as e:
            print(f"  No update: {e}", flush=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--model", choices=CHAT, default="4b", help="0.6b is faster, 14b is better and needs 16 GB RAM")
    ap.add_argument("--ingest", nargs="*", metavar="RESOURCE_ID", help="load these data.gov.in resources at start")
    ap.add_argument("--max-rows", type=int, default=1000, help="rows to load per dataset (default 1000)")
    ap.add_argument("--no-browser", action="store_true")
    opts = ap.parse_args()
    RUNTIME.mkdir(exist_ok=True)
    if update.check_start():
        restart()
    store.init()
    try:
        web = server.serve()
    except OSError:
        sys.exit(f"Port {config.PORT} is in use. Is the app already running? Or set BHARAT_PORT to another number.")
    print("Bharat Data Agent")
    again = threading.Event()
    threading.Thread(target=boot, args=(opts,), daemon=True).start()
    threading.Thread(target=look_after, args=(web, again), daemon=True).start()
    if not opts.no_browser:
        webbrowser.open(f"http://127.0.0.1:{config.PORT}")
    try:
        web.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping")
    finally:
        mcp.stop()
        end_children()
    if again.is_set():
        web.server_close()
        restart()


def restart():
    """Start again in the same process, so the new files are read."""
    args = [a for a in sys.argv[1:] if a != "--no-browser"]
    sys.stdout.flush()
    os.execv(sys.executable, [sys.executable, str(config.ROOT / "start.py"), *args, "--no-browser"])


if __name__ == "__main__":
    import signal
    signal.signal(signal.SIGTERM, lambda *a: (_ for _ in ()).throw(KeyboardInterrupt()))
    main()
