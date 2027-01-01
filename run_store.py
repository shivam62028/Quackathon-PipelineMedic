"""Local SQLite checkpoints. Recovery never resumes external operations."""
import json
import sqlite3
import threading
from pathlib import Path


class RunStore:
    def __init__(self, path):
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(path), timeout=10, check_same_thread=False)
        self.lock = threading.RLock()
        with self.db:
            self.db.execute(
                "CREATE TABLE IF NOT EXISTS runs "
                "(id TEXT PRIMARY KEY, created REAL NOT NULL, payload TEXT NOT NULL)"
            )

    def save(self, run):
        encoded = json.dumps(run, ensure_ascii=True)
        with self.lock, self.db:
            self.db.execute(
                "INSERT INTO runs VALUES (?,?,?) "
                "ON CONFLICT(id) DO UPDATE SET payload=excluded.payload",
                (run["id"], run.get("created", 0), encoded),
            )

    def load(self):
        with self.lock:
            rows = self.db.execute(
                "SELECT payload FROM runs ORDER BY created DESC LIMIT 500"
            ).fetchall()
        result = {}
        for (payload,) in reversed(rows):
            run = json.loads(payload)
            if run.get("status") in ("publishing", "investigating"):
                run["status"] = (
                    "publication outcome unknown - inspect remote state"
                    if run["status"] == "publishing"
                    else "interrupted - start a new investigation"
                )
                run.setdefault("trace", []).append({
                    "stage": "Recovered local checkpoint",
                    "status": "warning",
                    "detail": "The server stopped during work. No external operation was resumed.",
                    "elapsed_ms": None,
                    "time": "restart",
                })
                self.save(run)
            if (run.get("sandbox") or {}).get("state") == "running":
                run["sandbox"].update(state="interrupted", message="Server restarted during sandbox validation. No passing result is available.")
                self.save(run)
            result[run["id"]] = run
        return result

    def close(self):
        with self.lock:
            self.db.close()
