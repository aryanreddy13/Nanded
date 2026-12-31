"""A genuine redis-server for the tests that need one. REDIS_SERVER names its program; without it those tests are skipped."""
import os
import subprocess
import tempfile
import time

import redis

PROGRAM = os.environ.get("REDIS_SERVER")


class RealRedis:
    def __init__(self, port: int):
        self.port, self.url, self.process = port, f"redis://127.0.0.1:{port}/0", None
        self.start()

    def start(self) -> None:
        self.process = subprocess.Popen([PROGRAM, "--port", str(self.port), "--bind", "127.0.0.1", "--save", "", "--appendonly", "no"],
                                        cwd=tempfile.gettempdir(), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
        self.client = redis.Redis.from_url(self.url, decode_responses=True)
        for _ in range(100):
            try:
                self.client.ping()
                return
            except redis.RedisError:
                time.sleep(0.1)
        raise RuntimeError("redis-server did not start")

    def stop(self) -> None:
        if self.process and self.process.poll() is None:
            self.process.kill()
            self.process.wait(10)
