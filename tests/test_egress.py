"""A closed-book episode's proxy tunnels to the hosts its run names and refuses everything else."""

import asyncio

import pytest

from kinex_eval.task_harness.egress import allowed, serve


def test_the_allowlist_is_hosts_with_port_443_unless_given():
    assert allowed("chatgpt.com, Auth.OpenAI.com,models.example:8443") == {
        ("chatgpt.com", 443), ("auth.openai.com", 443), ("models.example", 8443)}
    for value in ("", " , ", "host:https", ":443"):
        with pytest.raises(ValueError):
            allowed(value)


def test_the_proxy_tunnels_to_allowed_hosts_alone(capsys):
    async def scenario():
        async def echo(reader, writer):
            writer.write(b"upstream:" + await reader.read(5))
            await writer.drain()
            writer.close()

        upstream = await asyncio.start_server(echo, "127.0.0.1", 0)
        port = upstream.sockets[0].getsockname()[1]
        hosts = {("127.0.0.1", port)}
        proxy = await asyncio.start_server(lambda reader, writer: serve(hosts, reader, writer), "127.0.0.1", 0)

        async def ask(request, payload=b""):
            reader, writer = await asyncio.open_connection("127.0.0.1", proxy.sockets[0].getsockname()[1])
            writer.write(request)
            await writer.drain()
            status = await reader.readuntil(b"\r\n\r\n")
            if payload:
                writer.write(payload)
                await writer.drain()
            body = await reader.read()
            writer.close()
            return status.split(b"\r\n")[0], body

        async with upstream, proxy:
            tunnel = await ask(b"CONNECT 127.0.0.1:%d HTTP/1.1\r\nHost: x\r\n\r\n" % port, b"hello")
            refused = await ask(b"CONNECT raw.githubusercontent.com:443 HTTP/1.1\r\n\r\n")
            other_port = await ask(b"CONNECT 127.0.0.1:%d HTTP/1.1\r\n\r\n" % (port + 1))
            plain = await ask(b"GET http://127.0.0.1:%d/ HTTP/1.1\r\nHost: x\r\n\r\n" % port)
            # The health probe connects and asks nothing.
            _, probe = await asyncio.open_connection("127.0.0.1", proxy.sockets[0].getsockname()[1])
            probe.close()
            await asyncio.sleep(.1)
        return tunnel, refused, other_port, plain

    tunnel, refused, other_port, plain = asyncio.run(scenario())
    assert tunnel == (b"HTTP/1.1 200 Connection established", b"upstream:hello")
    assert refused == other_port == plain == (b"HTTP/1.1 403 Forbidden", b"")
    log = capsys.readouterr().out.splitlines()
    assert [line.split()[0] for line in log] == ["tunnel", "refused", "refused", "refused"]
    assert log[1] == "refused raw.githubusercontent.com:443"
