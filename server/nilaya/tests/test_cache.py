"""nilaya/cache.py: every request's cache object uses the same Redis connections."""

from django.test import SimpleTestCase

from nilaya.cache import RedisCache


class CacheTests(SimpleTestCase):
    def test_cache_objects_share_one_pool_per_server(self):
        pool = lambda url: RedisCache(url, {})._cache._get_connection_pool(write=True)  # noqa: E731  (nothing connects)
        self.assertIs(pool("redis://localhost:1/2"), pool("redis://localhost:1/2"))
        self.assertIsNot(pool("redis://localhost:1/2"), pool("redis://localhost:1/3"))
