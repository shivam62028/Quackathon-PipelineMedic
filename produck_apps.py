"""Client for Produck's own local MCP server (`produck mcp`), installed with the Produck plugin.

The hosted router (agentic.tryproduck.com/mcp) binds a connected GitHub account to only a few
routes. Produck's app tools run on that same connected account and cover the rest. No GitHub
credential is read or stored here: Produck holds the connection.
"""
import asyncio
import json
import os
import shutil

CALL_TIMEOUT = 90
MAX_LINE = 2 ** 25


class AppToolError(Exception):
    pass


class ProduckAppTools:
    def __init__(self):
        self.command = shutil.which("produck")
        self.process = None
        self.seq = 0

    @property
    def available(self):
        return bool(self.command)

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

    async def _start(self):
        if self.process:
            return
        if not self.available:
            raise AppToolError("The Produck plugin is not installed on this computer.")
        # The local server uses the linked computer, not the hosted API key.
        env = {k: v for k, v in os.environ.items() if k != "PRODUCK_API_KEY"}
        self.process = await asyncio.create_subprocess_exec(
            self.command, "mcp", env=env, limit=MAX_LINE, stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
        await self._rpc("initialize", {"protocolVersion": "2025-03-26", "capabilities": {},
                                       "clientInfo": {"name": "PipelineMedic", "version": "0.1.0"}})
        await self._send({"jsonrpc": "2.0", "method": "notifications/initialized", "params": {}})

    async def _send(self, message):
        self.process.stdin.write((json.dumps(message) + "\n").encode())
        await self.process.stdin.drain()

    async def _rpc(self, method, params):
        self.seq += 1
        ident = self.seq
        await self._send({"jsonrpc": "2.0", "id": ident, "method": method, "params": params})

        async def answer():
            while True:
                line = await self.process.stdout.readline()
                if not line:
                    raise AppToolError("Produck's local MCP server closed the connection.")
                message = json.loads(line)
                if message.get("id") == ident and "method" not in message:
                    return message
        try:
            message = await asyncio.wait_for(answer(), CALL_TIMEOUT)
        except asyncio.TimeoutError as exc:
            raise AppToolError("Produck's local MCP server timed out. Inspect remote state before repeating a write.") from exc
        if "error" in message:
            raise AppToolError(str(message["error"].get("message", "unknown"))[:300])
        return message.get("result", {})

    async def run(self, tool, arguments):
        """Run one app tool on the connected account and return its decoded JSON body."""
        await self._start()
        result = await self._rpc("tools/call", {"name": "produck_run_app_tool",
                                                "arguments": {"tool": tool, "arguments": arguments}})
        texts = [c.get("text", "") for c in result.get("content", []) if c.get("type") == "text"]
        if any("Daemon fetch failed" in t and "ECONNREFUSED" in t for t in texts):
            raise AppToolError("Produck's local service is not running. Start it with `produck daemon`, then retry.")
        # Provider errors arrive as plain text without isError, so only Produck's receipt counts as success.
        if result.get("isError") or len(texts) < 2 or not texts[0].startswith("Produck ran " + tool + " "):
            raise AppToolError(f"{tool}: " + (" ".join(texts) or "empty response")[:300])
        try:
            return json.loads(texts[1])
        except ValueError as exc:
            raise AppToolError(f"{tool}: result is not complete JSON. Produck cuts results at 50,000 characters.") from exc
