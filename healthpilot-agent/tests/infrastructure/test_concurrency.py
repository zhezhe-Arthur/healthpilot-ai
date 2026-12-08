
import threading

import pytest

from concurrent.futures import ThreadPoolExecutor

from app.infrastructure.concurrency import (
    ModelConcurrencyLimiter,
    ModelConcurrencyError,
)


# ==========================================
# 1. 正常获取执行名额
# ==========================================

def test_acquire_slot():

    limiter = ModelConcurrencyLimiter(
        name="test",
        max_concurrency=1,
        queue_timeout=0.1,
    )

    with limiter.slot():

        result = "执行成功"

    assert result == "执行成功"


# ==========================================
# 2. 执行完成后释放名额
# ==========================================

def test_release_slot():

    limiter = ModelConcurrencyLimiter(
        name="test",
        max_concurrency=1,
        queue_timeout=0.1,
    )

    # 连续执行5次
    for _ in range(5):

        with limiter.slot():

            pass


# ==========================================
# 3. 异常时仍然释放名额
# ==========================================

def test_release_after_exception():

    limiter = ModelConcurrencyLimiter(
        name="test",
        max_concurrency=1,
        queue_timeout=0.1,
    )

    with pytest.raises(RuntimeError):

        with limiter.slot():

            raise RuntimeError(
                "模拟模型执行异常"
            )

    # 上一次执行失败后，
    # 仍然可以再次获取执行名额
    with limiter.slot():

        assert True


# ==========================================
# 4. 排队超时
# ==========================================

def test_queue_timeout():

    limiter = ModelConcurrencyLimiter(
        name="test",
        max_concurrency=1,
        queue_timeout=0.05,
    )

    # 占用唯一的执行名额
    with limiter.slot():

        # 第二次获取必须超时
        with pytest.raises(
            ModelConcurrencyError
        ):

            with limiter.slot():

                pytest.fail(
                    "不应该获得执行名额"
                )


# ==========================================
# 5. 超时后容量不会被错误释放
# ==========================================

def test_timeout_does_not_release_slot():

    limiter = ModelConcurrencyLimiter(
        name="test",
        max_concurrency=1,
        queue_timeout=0.05,
    )

    with limiter.slot():

        # 连续两次获取都应该失败
        for _ in range(2):

            with pytest.raises(
                ModelConcurrencyError
            ):

                with limiter.slot():

                    pytest.fail(
                        "超时后不能错误释放名额"
                    )

    # 原有任务正常完成后，
    # 才允许再次获取执行名额
    with limiter.slot():

        assert True


# ==========================================
# 6. 验证真实多线程并发限制
# ==========================================

def test_max_concurrency():

    limiter = ModelConcurrencyLimiter(
        name="test",
        max_concurrency=3,
        queue_timeout=10,
    )

    active = 0
    peak = 0

    lock = threading.Lock()

    # 前三个任务同时进入，
    # 用 Barrier 确保达到并发上限
    barrier = threading.Barrier(
        3,
        timeout=5,
    )

    def worker(index):

        nonlocal active
        nonlocal peak

        with limiter.slot():

            with lock:

                active += 1
                peak = max(peak, active)

            try:

                if index < 3:

                    barrier.wait()

                return index

            finally:

                with lock:

                    active -= 1

    # 创建10个工作线程，
    # 但模型限制器只允许3个同时执行
    with ThreadPoolExecutor(
        max_workers=10
    ) as executor:

        futures = [
            executor.submit(worker, index)
            for index in range(10)
        ]

        results = [
            future.result(timeout=15)
            for future in futures
        ]

    assert len(results) == 10

    assert peak == 3

    assert active == 0

    print(f"\n模型实际最大并发：{peak}")


# ==========================================
# 7. 不同限制器互不影响
# ==========================================

def test_independent_limiters():

    local = ModelConcurrencyLimiter(
        name="local",
        max_concurrency=1,
        queue_timeout=0.1,
    )

    remote = ModelConcurrencyLimiter(
        name="remote",
        max_concurrency=1,
        queue_timeout=0.1,
    )

    # 即使本地模型正在执行，
    # 远程模型依然可以获取执行名额
    with local.slot():

        with remote.slot():

            assert True


# ==========================================
# 8. 非法并发容量（2条）
# ==========================================

@pytest.mark.parametrize(
    "capacity",
    [0, -1],
)
def test_invalid_capacity(capacity):

    with pytest.raises(ValueError):

        ModelConcurrencyLimiter(
            name="test",
            max_concurrency=capacity,
            queue_timeout=1,
        )


# ==========================================
# 9. 非法排队超时（2条）
# ==========================================

@pytest.mark.parametrize(
    "timeout",
    [0, -1],
)
def test_invalid_queue_timeout(timeout):

    with pytest.raises(ValueError):

        ModelConcurrencyLimiter(
            name="test",
            max_concurrency=1,
            queue_timeout=timeout,
        )


@pytest.mark.parametrize("capacity", [True, 1.5, float("nan"), "2"])
def test_capacity_must_be_an_integer(capacity):
    with pytest.raises(ValueError):
        ModelConcurrencyLimiter("test", capacity, 1)


@pytest.mark.parametrize("timeout", [True, float("nan"), float("inf"), "1"])
def test_timeout_must_be_finite(timeout):
    with pytest.raises(ValueError):
        ModelConcurrencyLimiter("test", 1, timeout)


def test_duplicate_context_exit_does_not_inflate_capacity():
    limiter = ModelConcurrencyLimiter("test", 1, 0.02)
    lease = limiter.slot()
    lease.__enter__()
    lease.__exit__(None, None, None)
    lease.__exit__(None, None, None)
    with limiter.slot(), pytest.raises(ModelConcurrencyError), limiter.slot():
        pass
    # 信号量本身也拒绝非持有方过量释放。
    with pytest.raises(ValueError):
        limiter._semaphore.release()


@pytest.mark.parametrize("when", ["queued", "executing"])
def test_async_cancellation_never_leaks_or_inflates_capacity(when):
    import asyncio

    limiter = ModelConcurrencyLimiter("test", 1, 0.02)

    async def scenario():
        started = asyncio.Event()

        async def worker():
            started.set()
            async with limiter.async_slot():
                await asyncio.Event().wait()

        lease = limiter.slot() if when == "queued" else None
        if lease:
            lease.__enter__()
        task = asyncio.create_task(worker())
        await started.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        if lease:
            with pytest.raises(ModelConcurrencyError):
                async with limiter.async_slot():
                    pytest.fail("取消排队不能释放其他任务持有的名额")
            lease.__exit__(None, None, None)
        async with limiter.async_slot():
            with pytest.raises(ModelConcurrencyError), limiter.slot():
                pass

    asyncio.run(scenario())


def test_sync_async_compete_for_one_capacity():
    import asyncio

    limiter = ModelConcurrencyLimiter("test", 1, 1)
    entered = threading.Event()
    release = threading.Event()

    def sync_worker():
        with limiter.slot():
            entered.set()
            assert release.wait(3)

    async def scenario():
        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(sync_worker)
            assert entered.wait(2)
            acquired = False

            async def async_worker():
                nonlocal acquired
                async with limiter.async_slot():
                    acquired = True

            task = asyncio.create_task(async_worker())
            try:
                await asyncio.sleep(0.03)
                assert not acquired
            finally:
                release.set()
            await asyncio.wait_for(task, 2)
            future.result(2)
            assert acquired

    asyncio.run(scenario())
