"""Client for Produck's own local MCP server (`produck mcp`), installed with the Produck plugin.

The hosted router (agentic.tryproduck.com/mcp) binds a connected GitHub account to only a few
routes. Produck's app tools run on that same connected account and cover the rest. This process
starts the server itself, so it does not depend on tools that Claude or Codex have loaded. No
GitHub credential is read or stored here: Produck holds the connection.
"""
import asyncio
import json
import os
import shutil
from pathlib import Path

CALL_TIMEOUT = 90
MAX_LINE = 2 ** 25
START_SERVICE = "Produck's local service is not running. Start it with `produck daemon`, then retry."


class AppToolError(Exception):
    stage = "execution"
    ambiguous = False  # True when the request was sent but its outcome was not received.

    def __init__(self, message, ambiguous=None):
        super().__init__(message)
        if ambiguous is not None:
            self.ambiguous = ambiguous


class AppServiceDown(AppToolError):
    stage = "authorization"


class AppResultCut(AppToolError):
    """The tool ran, but Produck returned only part of its result."""
    stage = "evidence"
    ambiguous = True


def find_command():
    """The installed `produck` command, also when this process has an older PATH without it."""
    found = shutil.which("produck")
    if found:
        return found
    home = Path(os.getenv("PRODUCK_HOME") or Path.home() / ".produck")
    target = home / "bin" / ("produck.cmd" if os.name == "nt" else "produck")
    return str(target) if target.is_file() else None


class ProduckAppTools:
    def __init__(self, command=None):
        found = None if command else find_command()
        self.command = command or ([found, "mcp"] if found else None)
        self.problem = None if self.command else (
            "The Produck plugin is not installed on this computer (no `produck` command on PATH or in ~/.produck/bin).")
        self.account = None
        self.process = None
        self.seq = 0

    @property
    def available(self):
        return bool(self.command) and not self.problem

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        process, self.process = self.process, None
        if process is None:
            return
        process.stdin.close()
        try:
            await asyncio.wait_for(process.wait(), 5)
        except asyncio.TimeoutError:
            process.kill()
            await process.wait()

    async def check(self):
        """Prove that the service answers and GitHub is connected. Sets problem instead of raising."""
        if not self.command:
            return
        self.problem = self.account = None
        try:
            await self._start()
            result = await self._rpc("tools/call", {"name": "produck_list_connections", "arguments": {}})
            texts = self._texts(result)
            if result.get("isError") or not texts:
                raise AppToolError(" ".join(texts)[:300] or "empty response")
            github = [c for c in json.loads(texts[0]).get("connections", []) if c.get("app") == "github"]
        except AppServiceDown as exc:
            self.problem = str(exc)
        except (AppToolError, OSError, ValueError) as exc:
            self.problem = f"Produck's app tools did not answer: {exc}"
        else:
            connected = [c for c in github if c.get("state") == "connected"]
            if len(connected) == 1:
                self.account = connected[0].get("account")
            elif connected:
                self.problem = "Several GitHub accounts are connected in Produck. Keep one, so that writes cannot use the wrong one."
            elif github:
                self.problem = "Produck's GitHub connection needs you to sign in again on the Connections page."
            else:
                self.problem = "GitHub is not connected in Produck. Connect it on the Connections page."

    async def _start(self):
        if self.process:
            return
        if not self.command:
            raise AppToolError(self.problem)
        # The local server uses the linked computer, not the hosted API key.
        env = {k: v for k, v in os.environ.items() if k != "PRODUCK_API_KEY"}
        self.process = await asyncio.create_subprocess_exec(
            *self.command, env=env, limit=MAX_LINE, stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
        await self._rpc("initialize", {"protocolVersion": "2025-03-26", "capabilities": {},
                                       "clientInfo": {"name": "PipelineMedic", "version": "0.1.0"}})
        await self._send({"jsonrpc": "2.0", "method": "notifications/initialized", "params": {}})

    async def _send(self, message):
        try:
            self.process.stdin.write((json.dumps(message) + "\n").encode())
            await self.process.stdin.drain()
        except OSError as exc:
            raise AppToolError("Produck's local MCP server closed the connection.", ambiguous=True) from exc

    async def _rpc(self, method, params):
        self.seq += 1
        ident = self.seq
        await self._send({"jsonrpc": "2.0", "id": ident, "method": method, "params": params})

        async def answer():
            while True:
                line = await self.process.stdout.readline()
                if not line:
                    raise AppToolError("Produck's local MCP server closed the connection.", ambiguous=True)
                message = json.loads(line)
                if message.get("id") == ident and "method" not in message:
                    return message
        try:
            message = await asyncio.wait_for(answer(), CALL_TIMEOUT)
        except asyncio.TimeoutError as exc:
            raise AppToolError("Produck's local MCP server timed out.", ambiguous=True) from exc
        except ValueError as exc:
            raise AppToolError("Produck's local MCP server sent an unreadable message.", ambiguous=True) from exc
        if "error" in message:
            raise AppToolError(str(message["error"].get("message", "unknown"))[:300])
        return message.get("result", {})

    @staticmethod
    def _texts(result):
        texts = [c.get("text", "") for c in result.get("content", []) if c.get("type") == "text"]
        for text in texts:
            if text.startswith("Daemon fetch failed"):
                if "ECONNREFUSED" in text:
                    raise AppServiceDown(START_SERVICE)
                raise AppToolError(text[:300], ambiguous=True)
        return texts

    async def run(self, tool, arguments):
        """Run one app tool on the connected account and return its decoded JSON body."""
        await self._start()
        result = await self._rpc("tools/call", {"name": "produck_run_app_tool",
                                                "arguments": {"tool": tool, "arguments": arguments}})
        texts = self._texts(result)
        # Provider errors arrive as plain text without isError, so only Produck's receipt counts as success.
        if result.get("isError") or len(texts) < 2 or not texts[0].startswith("Produck ran " + tool + " "):
            raise AppToolError(f"{tool}: " + (" ".join(texts) or "empty response")[:300])
        try:
            return json.loads(texts[1])
        except ValueError as exc:
            raise AppResultCut(f"{tool}: result is not complete JSON. Produck cuts results at 50,000 characters; "
                               "refusing to act on partial data.") from exc
