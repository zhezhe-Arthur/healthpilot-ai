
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
