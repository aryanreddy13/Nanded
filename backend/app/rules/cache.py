"""A shared copy of the policy versions in Redis, so that a process need not read and send them from the database.

Redis is never the authority. The database says which version is in force (store.py asks it on every request); an entry
here is found by that version and used only if its digest is the one the database names. So an entry that is old, torn or
changed is ignored, and losing Redis, or a message, costs time and never correctness."""
import json
import logging
import threading
from collections import Counter
from typing import Callable

log = logging.getLogger("nyaya.policy_cache")
PREFIX = "nyaya:policy"
CHANNEL = f"{PREFIX}:changed"


class NoCache:
    """Used without REDIS_URL: every process keeps the version it uses in memory (store.py)."""
    kind = "memory"

    def __init__(self) -> None:
        self.counts: Counter = Counter()

    def get(self, domain: str, version: int) -> tuple[str, dict[str, str]] | None:
        return None

    def put(self, domain: str, version: int, digest: str, files: dict[str, str]) -> None: ...
    def changed(self, domain: str, version: int) -> bool: return True
    def listen(self, on_change: Callable[[str, int], None]) -> None: ...
    def close(self) -> None: ...


class RedisCache(NoCache):
    kind = "redis"

    def __init__(self, url: str, ttl_s: int):
        super().__init__()
        import redis

        self.ttl_s, self._error = ttl_s, redis.RedisError
        self.client = redis.Redis.from_url(url, decode_responses=True, socket_timeout=2.0, socket_connect_timeout=1.0)
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    @staticmethod
    def key(domain: str, version: int) -> str:
        return f"{PREFIX}:{domain}:v{version}"

    def _failed(self, what: str, e: Exception) -> None:
        self.counts["errors"] += 1
        log.warning("policy cache %s failed (%s); the database is used", what, type(e).__name__)

    def get(self, domain, version):
        try:
            raw = self.client.get(self.key(domain, version))
        except self._error as e:
            self._failed("read", e)
            return None
        try:
            entry = json.loads(raw) if raw else None
            if entry and entry["version"] == version:
                self.counts["hits"] += 1
                return entry["digest"], entry["files"]
        except (ValueError, KeyError, TypeError):
            log.warning("policy cache entry for %s v%s is damaged; ignored", domain, version)
        self.counts["misses"] += 1
        return None

    def put(self, domain, version, digest, files):
        try:
            self.client.set(self.key(domain, version), json.dumps({"version": version, "digest": digest, "files": files}), ex=self.ttl_s)
        except self._error as e:
            self._failed("write", e)

    def changed(self, domain, version) -> bool:
        """After a commit: drop every cached version of this domain and tell the other processes. False when Redis could
        not be told; they still see the new version in the database at their next request."""
        try:
            old = list(self.client.scan_iter(match=f"{PREFIX}:{domain}:v*"))
            pipe = self.client.pipeline()
            if old:
                pipe.delete(*old)
            pipe.publish(CHANNEL, json.dumps({"domain": domain, "version": version}))
            pipe.execute()
            self.counts["invalidations"] += 1
            return True
        except self._error as e:
            self._failed("invalidation", e)
            return False

    def listen(self, on_change):
        def run() -> None:
            while not self._stop.is_set():
                try:
                    with self.client.pubsub(ignore_subscribe_messages=True) as sub:
                        sub.subscribe(CHANNEL)
                        while not self._stop.is_set():
                            m = sub.get_message(timeout=1.0)
                            if m:
                                said = json.loads(m["data"])
                                self.counts["events"] += 1
                                on_change(said["domain"], int(said["version"]))
                except (self._error, ValueError, KeyError, OSError) as e:
                    if not self._stop.is_set():
                        self._failed("subscription", e)
                        self._stop.wait(5.0)

        self._thread = threading.Thread(target=run, name="policy-cache-events", daemon=True)
        self._thread.start()

    def close(self):
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=3)
        self.client.close()


def get_cache(url: str | None, ttl_s: int) -> NoCache:
    if not (url or "").strip():
        return NoCache()
    try:
        return RedisCache(url.strip(), ttl_s)
    except ImportError:
        log.warning("REDIS_URL is set but the redis package is not installed; policies are cached per process")
        return NoCache()
