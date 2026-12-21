"""The way out of a closed-book episode: an HTTP CONNECT proxy that tunnels to the model provider's hosts alone.

The agent's container sits on an internal network; this proxy, on that network and an outside one, is its only
route out. KINEX_EVAL_EGRESS_HOSTS names what it lets through: host or host:port entries (port 443 unless given),
separated by commas. Every other request, tunnel or plain, is refused, and each decision is logged.
"""

import asyncio
import contextlib
import os

PORT = 3128
VARIABLE = "KINEX_EVAL_EGRESS_HOSTS"


def allowed(value):
    """The (host, port) pairs a comma-separated host[:port] list names."""
    hosts = set()
    for entry in filter(None, (part.strip().lower() for part in value.split(","))):
        host, separator, port = entry.partition(":")
        if not host or (separator and not port.isdigit()):
            raise ValueError(f"Invalid egress host {entry!r}")
        hosts.add((host, int(port or 443)))
    if not hosts:
        raise ValueError(f"{VARIABLE} names no host")
    return hosts


async def _relay(reader, writer):
    try:
        while data := await reader.read(65536):
            writer.write(data)
            await writer.drain()
    except ConnectionError:
        pass
    finally:
        with contextlib.suppress(Exception):
            writer.close()


async def serve(hosts, reader, writer):
    target = None
    try:
        head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 10)
    except (asyncio.IncompleteReadError, asyncio.LimitOverrunError, asyncio.TimeoutError, ConnectionError):
        # No request: the health probe, or a connection dropped before it asked.
        writer.close()
        return
    try:
        method, target, _ = head.split(b"\r\n", 1)[0].decode("latin-1").split(" ", 2)
        host, _, port = target.lower().rpartition(":")
        if method != "CONNECT" or not port.isdigit() or (host, int(port)) not in hosts:
            raise PermissionError
        upstream_reader, upstream_writer = await asyncio.wait_for(asyncio.open_connection(host, int(port)), 20)
    except Exception as error:
        refused = isinstance(error, PermissionError)
        print(f"{'refused' if refused else 'failed'} {target}" + ("" if refused else f": {error!r}"), flush=True)
        with contextlib.suppress(Exception):
            writer.write(b"HTTP/1.1 %s\r\nConnection: close\r\nContent-Length: 0\r\n\r\n"
                         % (b"403 Forbidden" if refused else b"502 Bad Gateway"))
            await writer.drain()
            writer.close()
        return
    print(f"tunnel {target}", flush=True)
    writer.write(b"HTTP/1.1 200 Connection established\r\n\r\n")
    await writer.drain()
    await asyncio.gather(_relay(reader, upstream_writer), _relay(upstream_reader, writer))


async def main():
    hosts = allowed(os.environ.get(VARIABLE, ""))
    server = await asyncio.start_server(lambda reader, writer: serve(hosts, reader, writer), "0.0.0.0", PORT)
    print("egress to " + ", ".join(f"{host}:{port}" for host, port in sorted(hosts)), flush=True)
    async with server:
        await server.serve_forever()


if __name__ == "__main__":
    asyncio.run(main())
