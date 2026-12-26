"""nilaya/bodies.py: big request bodies are read from Daphne's temporary file a piece at a time."""

import asyncio
import io
from types import SimpleNamespace

from django.test import SimpleTestCase

from nilaya import bodies


class Server:
    """Daphne's part of it: starts the application, then queues the whole of the request's content."""

    async def application(self, scope, receive, send):
        got, self.pieces = b"", 0
        while True:
            message = await receive()
            got, self.pieces = got + message["body"], self.pieces + 1
            if not message["more_body"]:
                self.got, self.after = got, (await receive())["type"]
                return

    def create_application(self, protocol, scope):
        queue = asyncio.Queue()
        self.task = asyncio.ensure_future(self.application(scope=scope, receive=queue.get, send=None))
        return queue

    async def serve(self, body, kind="http"):
        protocol = SimpleNamespace(content=io.BytesIO(body))
        queue = self.create_application(protocol, {"type": kind})
        self.queued = protocol.content.read()
        queue.put_nowait({"type": "http.request", "body": self.queued, "more_body": False})
        queue.put_nowait({"type": "http.disconnect"})
        await self.task


class BodyTests(SimpleTestCase):
    def serve(self, body):
        class Patched(Server):
            pass
        bodies.install(Patched)
        server = Patched()
        asyncio.run(server.serve(body))
        self.assertEqual(server.got, body)
        self.assertEqual(server.after, "http.disconnect")
        return server

    def test_big_body_is_not_queued(self):
        server = self.serve(bytes(range(256)) * 4 * 2500)  # 2.4 MB
        self.assertEqual(server.queued, b"")
        self.assertGreater(server.pieces, 5)

    def test_small_bodies_go_daphnes_way(self):
        for body in (b"", b"x" * 1000, b"x" * bodies.BIG):
            self.assertEqual(self.serve(body).queued, body)

    def test_the_application_is_put_back(self):
        server = self.serve(b"x" * (bodies.BIG + 1))
        self.assertNotIn("reader", server.application.__qualname__)
        self.assertEqual(server.application.__func__, Server.application)
