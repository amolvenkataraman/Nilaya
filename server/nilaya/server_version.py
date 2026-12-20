"""X-Nilaya-Version on every /api/ answer: the platform's version (nilaya/platform.toml), so a client can tell which
Nilaya it talks to from any answer, a 401 or a 404 included, without a request of its own. The phone apps read it from
their first, unsigned check (GET /api/v3/me) and warn when the server is a major version newer than they support.
Only the version, no build or host details."""

from nilaya import registry

HEADER = "X-Nilaya-Version"


class ServerVersionMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if request.path.startswith("/api/"):
            response[HEADER] = registry.LOADED.version
        return response
