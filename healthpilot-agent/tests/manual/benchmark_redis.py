"""本机 Redis 基础设施压测；数据源和模型均模拟，不测试模型推理吞吐量。

python -m tests.manual.benchmark_redis --output ../docs/reports/redis-benchmark-2026-12-09.json
仅使用 healthpilot:test:<uuid> 前缀，所有写入带 TTL，不执行清库命令。
"""
import argparse
import json
import statistics
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from pathlib import Path
from queue import Empty, LifoQueue
from threading import Barrier, Event, Lock
from unittest.mock import Mock, patch
from urllib.parse import urlsplit
from uuid import uuid4

import httpx
import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from redis import BlockingConnectionPool, Redis
from redis.backoff import NoBackoff
from redis.exceptions import RedisError
from redis.retry import Retry

from app import main
from app.api import chat
from app.config import settings
from app.infrastructure import cache, rate_limiter
from app.infrastructure import service_auth, replay_protection, thread_ownership
from app.infrastructure.singleflight import SingleFlight
from app.runtime import RuntimeResult


class Metrics:
    def __init__(self):
        self.lock = Lock()
        self.reset()

    def reset(self):
        with self.lock:
            self.waits = []
            self.pool_timeouts = 0
            self.gets = self.hits = self.source_calls = 0


def make_pool(url, metrics, capacity, timeout):
    class MeasuredQueue(LifoQueue):
        def get(self, *args, **kwargs):
            started = time.perf_counter()
            timed_out = False
            try:
                return super().get(*args, **kwargs)
            except Empty:
                timed_out = True
                raise
            finally:
                elapsed = time.perf_counter() - started
                with metrics.lock:
                    metrics.waits.append(elapsed)
                    metrics.pool_timeouts += int(timed_out)

    return BlockingConnectionPool.from_url(url, max_connections=capacity, timeout=timeout,
        socket_connect_timeout=1, socket_timeout=1, decode_responses=True,
        retry=Retry(NoBackoff(), 0), queue_class=MeasuredQueue)


def percentile(values, p):
    ordered = sorted(values)
    index = (len(ordered) - 1) * p
    lower = int(index)
    upper = min(lower + 1, len(ordered) - 1)
    return ordered[lower] + (ordered[upper] - ordered[lower]) * (index - lower)


def run_case(url, concurrency, phase):
    metrics = Metrics()

    class MeasuredRedis(Redis):
        def get(self, key):
            value = super().get(key)
            with metrics.lock:
                metrics.gets += 1
                metrics.hits += int(value is not None)
            return value

    capacity = 1 if phase == "pool_timeout" else 20
    pool = make_pool(url, metrics, capacity, 0.05 if phase == "pool_timeout" else 1)
    client = MeasuredRedis(connection_pool=pool)
    prefix = "healthpilot:test:" + uuid4().hex
    key = prefix + ":synthetic"
    held = None
    model = Mock(return_value="模拟模型固定回答")

    def loader():
        with metrics.lock:
            metrics.source_calls += 1
        Event().wait(0.03)  # 模拟30ms数据源I/O，非同步正确性测试。
        return {"value": "synthetic"}

    def runtime_mock(message, **kwargs):
        cache.get_or_load(key, loader, ttl=15)
        return RuntimeResult(status="READY", data=model(message), thread_id=kwargs["thread_id"])

    test_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    class OwnerRedis:
        def set(self, *args, **kwargs):
            return client.set(*args, ex=30, **kwargs)
        def get(self, key):
            return client.get(key)
    now = int(time.time())
    tokens = [jwt.encode(dict(iss=settings.service_jwt_issuer, aud=[settings.service_jwt_audience],
                sub="10086", token_type="service", iat=now, exp=now+30, jti=str(uuid4())),
                test_key, algorithm="RS256") for _ in range(concurrency)]

    try:
        assert client.ping()
        with ExitStack() as stack:
            for target, name, value in [
                (cache, "get_redis_client", lambda: client),
                (cache, "cache_singleflight", SingleFlight()),
                (rate_limiter, "get_redis_client", lambda: client),
                (replay_protection, "get_redis_client", lambda: client),
                (thread_ownership, "get_redis_client", OwnerRedis),
                (service_auth, "load_public_key", lambda: test_key.public_key()),
                (main, "load_public_key", lambda: test_key.public_key()),
                (settings, "cache_key_prefix", prefix),
                (settings, "rate_limit_enabled", True),
                (settings, "rate_limit_chat_max_requests", concurrency),
                (settings, "rate_limit_global_max_requests", max(1, concurrency // 2)),
                (settings, "rate_limit_global_window_seconds", 10),
                (main, "ping_redis", client.ping),
                (main, "close_redis", lambda: None),
                (chat, "run_request", runtime_mock),
            ]:
                stack.enter_context(patch.object(target, name, value))
            if phase == "cache_warm":
                cache.get_or_load(key, loader, ttl=15)
            if phase == "api_rate":
                api = stack.enter_context(TestClient(main.create_app()))
            if phase == "pool_timeout":
                held = pool.get_connection()
            metrics.reset()
            start = []
            barrier = Barrier(concurrency + 1, action=lambda: start.append(time.perf_counter()), timeout=10)

            def worker(index):
                barrier.wait()
                began = time.perf_counter()
                status = "allowed"
                try:
                    if phase == "pool_timeout":
                        client.ping()
                    elif phase == "api_rate":
                        response = api.post("/api/v1/agent/chat", headers={"Authorization": "Bearer " + tokens[index]},
                                            json={"message": "虚构压力测试"})
                        status = "rejected" if response.status_code == 429 else "allowed"
                        if response.status_code not in (200, 429):
                            status = "error"
                    else:
                        assert cache.get_or_load(key, loader, ttl=15) == {"value": "synthetic"}
                except RedisError:
                    status = "error"
                return time.perf_counter() - began, status

            with ThreadPoolExecutor(max_workers=concurrency) as executor:
                tasks = [executor.submit(worker, i) for i in range(concurrency)]
                barrier.wait()
                results = [task.result(10) for task in tasks]
                elapsed = time.perf_counter() - start[0]

            latencies = [t * 1000 for t, _ in results]
            waits = [t * 1000 for t in metrics.waits]
            row = {
                "phase": phase, "concurrency": concurrency, "requests": len(results),
                "seconds": round(elapsed, 6), "throughput_rps": round(concurrency / elapsed, 2),
                "mean_ms": round(statistics.mean(latencies), 3),
                "p50_ms": round(percentile(latencies, .50), 3),
                "p95_ms": round(percentile(latencies, .95), 3),
                "p99_ms": round(percentile(latencies, .99), 3),
                "source_calls": metrics.source_calls, "model_mock_calls": model.call_count,
                "cache_gets": metrics.gets, "cache_hits": metrics.hits,
                "cache_hit_rate": round(metrics.hits / metrics.gets, 4) if metrics.gets else None,
                "allowed": sum(s == "allowed" for _, s in results),
                "rejected": sum(s == "rejected" for _, s in results),
                "errors": sum(s == "error" for _, s in results),
                "pool_capacity": capacity, "pool_acquisitions": len(waits),
                "pool_queue_total_ms": round(sum(waits), 3),
                "pool_queue_max_ms": round(max(waits, default=0), 3),
                "pool_queue_p95_ms": round(percentile(waits, .95), 3) if waits else 0,
                "pool_timeouts": metrics.pool_timeouts,
            }
            if phase == "pool_timeout":
                assert row["errors"] == row["pool_timeouts"] == concurrency
            else:
                assert row["errors"] == row["pool_timeouts"] == 0
                assert row["source_calls"] == (0 if phase == "cache_warm" else 1)
            if phase == "api_rate":
                assert row["allowed"] == concurrency // 2
                assert row["rejected"] == concurrency - concurrency // 2
                assert row["model_mock_calls"] == concurrency // 2
            return row
    finally:
        if held is not None:
            pool.release(held)
        try:
            for test_key in client.scan_iter(match=prefix + ":*"):
                client.delete(test_key)
        finally:
            client.close()
            pool.disconnect()


def main_cli():
    parser = argparse.ArgumentParser()
    parser.add_argument("--redis-url", default="redis://127.0.0.1:6379/0")
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    if urlsplit(args.redis_url).hostname not in {"127.0.0.1", "localhost", "::1"}:
        parser.error("只允许本机 Redis")

    def forbid(*args, **kwargs):
        raise AssertionError("基础设施压测禁止真实 HTTP / 模型调用")

    async def async_forbid(*args, **kwargs):
        forbid()

    with patch.object(httpx.HTTPTransport, "handle_request", forbid), \
         patch.object(httpx.AsyncHTTPTransport, "handle_async_request", async_forbid), \
         patch.object(urllib.request.OpenerDirector, "open", forbid):
        result = {
            "description": "真实本机 Redis + 模拟30ms数据源 + Mock模型；单次测量，不是模型推理吞吐量",
            "cache_hit_definition": "返回非空包装JSON的Redis GET数 / Redis GET总数，含Double Check，不含SingleFlight命中",
            "pool_wait_definition": "BlockingConnectionPool队列get耗时，含即时取出的微小开销，不含TCP建连",
            "pool_timeout_definition": "容量1的连接全程被测试持有，50ms获取超时是预期故障注入",
            "rows": [run_case(args.redis_url, n, phase) for n in (10, 40, 100)
                     for phase in ("cache_cold", "cache_warm", "api_rate", "pool_timeout")],
        }
    path = Path(args.output)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for row in result["rows"]:
        print(json.dumps(row, ensure_ascii=False))


if __name__ == "__main__":
    main_cli()
