"""The shared cache (settings.CACHES): Django's Redis cache with one connection pool per process.

Django makes a new cache object, with a pool of its own, for every request an ASGI server handles, and nothing closes
the old one's connection: each stayed open until Python's next full garbage collection (over 60 at a time under
load, and a process may only have so many files open). The pool is safe to share between threads, and it reconnects
by itself in a forked worker process."""

from django.core.cache.backends import redis

_pools = {}  # servers -> {server number: its connection pool}


class Client(redis.RedisCacheClient):
    def __init__(self, servers, *args, **kwargs):
        # redis-py allows 100 per pool: now that all requests share one, a Redis that stalls mustn't turn into errors.
        super().__init__(servers, *args, max_connections=1000, **kwargs)
        self._pools = _pools.setdefault(tuple(servers), {})


class RedisCache(redis.RedisCache):
    def __init__(self, server, params):
        super().__init__(server, params)
        self._class = Client
