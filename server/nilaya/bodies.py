"""Big uploads without holding them in memory.

Daphne has a request's whole body in a temporary file, but puts all of it in the application's queue, in 8 KB pieces,
before the application reads any: a 300 MB video took 315 MB of memory, which the process then kept until it was
restarted. install() (from nilaya/asgi.py) hands bodies over BIG to the application from that file, a piece at a time
as it asks for them. Smaller ones go Daphne's own way."""

import asyncio
import io

BIG = 1024 ** 2
PIECE = 256 * 1024


def reader(body, queued):
    """An ASGI receive(): `body`'s pieces, then what's `queued` (Daphne's own last, empty piece ends the body)."""
    async def receive():
        nonlocal body
        if body is not None:
            piece = body.read(PIECE)
            if piece:
                await asyncio.sleep(0)  # let other requests run between pieces
                return {"type": "http.request", "body": piece, "more_body": True}
            body.close()
            body = None
        return await queued()
    return receive


def install(server):
    """Make `server` (daphne.server.Server, the class) read big bodies as they're asked for."""
    create = server.create_application

    def create_application(self, protocol, scope):
        content = getattr(protocol, "content", None)
        if scope["type"] != "http" or content is None or content.seek(0, io.SEEK_END) <= BIG:
            if content is not None:
                content.seek(0)
            return create(self, protocol, scope)
        content.seek(0)
        protocol.content = io.BytesIO()  # what Daphne queues: one empty, last piece
        application = self.application

        def with_reader(scope, receive, send):
            return application(scope=scope, receive=reader(content, receive), send=send)
        self.application = with_reader
        try:
            return create(self, protocol, scope)
        finally:
            self.application = application
    server.create_application = create_application
