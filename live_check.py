"""Read-only live Produck verification. Never writes to a repository."""
import asyncio
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from app import PreflightBody, produck_preflight

async def main():
    body = PreflightBody(repo=sys.argv[1]) if len(sys.argv) > 1 else PreflightBody()
    report = {"timestamp": datetime.now(timezone.utc).isoformat(), **await produck_preflight(body)}
    text = json.dumps(report, indent=2)
    Path("live-execution.json").write_text(text, encoding="utf-8")
    print(text)
    return 0 if report["repair_ready"] else 1

if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
