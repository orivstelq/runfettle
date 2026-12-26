import asyncio
import sys

from .connector import FRAME_LIMIT, PROTOCOL, tool_list
from .contracts import Conflict, Invalid, ServiceUnavailable, dump, identifier, read_json


async def _stdio(path, name, arguments, allow_write):
    argv = [sys.executable, "-m", "runfettle.connector", str(path)]
    if allow_write:
        argv.append("--approval-channel")
    child = await asyncio.create_subprocess_exec(
        *argv,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
        limit=FRAME_LIMIT,
        env={"PATH": "/usr/bin:/bin", "PYTHONUTF8": "1"},
    )
    try:

        async def send(method, params, request_id=None):
            body = {"jsonrpc": "2.0", "method": method, "params": params}
            if request_id is not None:
                body["id"] = request_id
            child.stdin.write((dump(body) + "\n").encode())
            await child.stdin.drain()
            if request_id is None:
                return None
            raw = await child.stdout.readline()
            data = read_json(raw)
            if not isinstance(data, dict) or data.get("id") != request_id:
                raise ServiceUnavailable("connector returned an invalid response")
            result = data.get("result")
            if not isinstance(result, dict):
                raise ServiceUnavailable("connector result is unavailable")
            return result

        hello = await send(
            "initialize",
            {
                "protocolVersion": PROTOCOL,
                "capabilities": {},
                "clientInfo": {"name": "runfettle", "version": "1.0.0"},
            },
            1,
        )
        if hello.get("protocolVersion") != PROTOCOL:
            raise ServiceUnavailable("connector version is unsupported")
        await send("notifications/initialized", {})
        registered = await send("tools/list", {}, 2)
        contract = next(item for item in tool_list(allow_write) if item["name"] == name)
        if contract not in registered.get("tools", []):
            raise ServiceUnavailable("connector schema changed")
        result = await send("tools/call", {"name": name, "arguments": arguments}, 3)
        payload = result.get("structuredContent")
        if not isinstance(payload, dict):
            raise ServiceUnavailable("connector did not return structured content")
        if result.get("isError"):
            if payload.get("code") == "Conflict":
                raise Conflict("the connector rejected a stale or conflicting effect")
            raise Invalid("registered connector rejected the object or operation")
        return payload
    finally:
        if child.returncode is None:
            try:
                child.terminate()
            except ProcessLookupError:
                pass
            try:
                await asyncio.wait_for(child.wait(), timeout=0.5)
            except TimeoutError:
                child.kill()
                await child.wait()


def invoke(path, name, arguments, *, timeout, allow_write=False):
    identifier(name)
    if name not in {item["name"] for item in tool_list(allow_write)}:
        raise Invalid("tool not registered for this connector session")

    async def bounded_call():
        async with asyncio.timeout(timeout):
            return await _stdio(path, name, arguments, allow_write)

    try:
        return asyncio.run(bounded_call())
    except (TimeoutError, OSError, ValueError) as exc:
        if isinstance(exc, (Invalid, Conflict, ServiceUnavailable)):
            raise
        raise ServiceUnavailable("connector transport unavailable") from exc
