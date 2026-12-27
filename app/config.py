"""Paths and settings shared by every module."""
import json
import os
import secrets
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
DB = DATA / "rag.db"
SESSIONS = DATA / "sessions"
CONFIG = ROOT / "config"
SETTINGS = CONFIG / "settings.json"
SECRETS = CONFIG / "secrets.json"
WORKSPACE = Path(os.environ.get("BHARAT_WORKSPACE") or ROOT / "workspace").resolve()

HOST = "127.0.0.1"
PORT = int(os.environ.get("BHARAT_PORT", "8760"))
CHAT_PORT = PORT + 1
EMBED_PORT = PORT + 2
CTX = int(os.environ.get("BHARAT_CTX", "16384"))

# Keeps web pages in the browser from using the model servers directly.
MODEL_KEY = secrets.token_hex(16)

# Changed by start.py once the model is chosen.
state = {"ready": False, "stage": "Starting", "chat_model": "", "embed_model": ""}
_lock = threading.Lock()

for p in (DATA, SESSIONS, CONFIG / "skills", CONFIG / "commands", WORKSPACE):
    p.mkdir(parents=True, exist_ok=True)


def settings():
    try:
        return json.loads(SETTINGS.read_text("utf-8"))
    except FileNotFoundError:
        return {}
    except ValueError as e:
        print(f"config/settings.json is not valid JSON, ignoring it: {e}")
        return {}


def api_key():
    if os.environ.get("DATA_GOV_IN_API_KEY"):
        return os.environ["DATA_GOV_IN_API_KEY"]
    try:
        return json.loads(SECRETS.read_text("utf-8")).get("api_key", "")
    except (FileNotFoundError, ValueError):
        return ""


def save_api_key(key):
    with _lock:
        SECRETS.write_text(json.dumps({"api_key": key.strip()}), "utf-8")
        try:
            SECRETS.chmod(0o600)
        except OSError:
            pass
