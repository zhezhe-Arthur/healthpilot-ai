
import threading

from concurrent.futures import (
    ThreadPoolExecutor,
    Future,
)

from unittest.mock import Mock

import pytest

from app.infrastructure.singleflight import (
    SingleFlight,
    SingleFlightTimeoutError,
)


# ==========================================
# 1. 正常任务执行
# ==========================================

def test_normal_execution():

    sf = SingleFlight()

    result = sf.run(
        "test:key",
        lambda: {"weight": 75},
    )

    assert result == {"weight": 75}


# ==========================================
# 2. 相同 Key 的并发请求只执行一次
# ==========================================

def test_same_key_single_execution(monkeypatch):

    sf = SingleFlight()

    started = threading.Event()
    waiting = threading.Event()
    release = threading.Event()

    original_result = Future.result

    def observed_result(self, *args, **kwargs):

        # 确认 Follower 已经开始等待
        waiting.set()

        return original_result(
            self,
            *args,
            **kwargs,
        )

    monkeypatch.setattr(
        Future,
        "result",
        observed_result,
    )

    def load():

        started.set()

        if not release.wait(timeout=5):
            raise TimeoutError("测试任务超时")

        return {"weight": 75}

    loader = Mock(side_effect=load)

    with ThreadPoolExecutor(
        max_workers=2
    ) as executor:

        leader = executor.submit(
            sf.run,
            "test:key",
            loader,
        )

        try:

            assert started.wait(timeout=3)

            follower = executor.submit(
                sf.run,
                "test:key",
                loader,
            )

            assert waiting.wait(timeout=3)

        finally:

            release.set()

        assert leader.result(timeout=5) == {
            "weight": 75
        }

        assert follower.result(timeout=5) == {
            "weight": 75
        }

    loader.assert_called_once()


# ==========================================
# 3. 不同 Key 可以并行执行
# ==========================================

def test_different_keys_parallel():

    sf = SingleFlight()

    # 两个任务必须同时进入，
    # 否则 Barrier 会超时。
    barrier = threading.Barrier(
        2,
        timeout=3,
    )

    def load(value):

        barrier.wait()

        return value

    with ThreadPoolExecutor(
        max_workers=2
    ) as executor:

        task_a = executor.submit(
            sf.run,
            "key:a",
            lambda: load("A"),
        )

        task_b = executor.submit(
            sf.run,
            "key:b",
            lambda: load("B"),
        )

        assert task_a.result(timeout=5) == "A"

        assert task_b.result(timeout=5) == "B"


# ==========================================
# 4. 任务完成后允许重新执行
# ==========================================

def test_task_cleanup():

    sf = SingleFlight()

    loader = Mock(
        side_effect=["A", "B"]
    )

    assert sf.run("key", loader) == "A"

    assert sf.run("key", loader) == "B"

    assert loader.call_count == 2


# ==========================================
# 5. 原始任务异常后允许重新执行
# ==========================================

def test_exception_cleanup():

    sf = SingleFlight()

    loader = Mock(
        side_effect=RuntimeError(
            "数据源异常"
        )
    )

    with pytest.raises(RuntimeError):

        sf.run("key", loader)

    result = sf.run(
        "key",
        lambda: "恢复成功",
    )

    assert result == "恢复成功"


# ==========================================
# 6. 等待超时不重复执行任务
# ==========================================

def test_follower_timeout():

    sf = SingleFlight()

    started = threading.Event()

    release = threading.Event()

    def load():

        started.set()

        if not release.wait(timeout=5):
            raise TimeoutError("测试任务超时")

        return "执行成功"

    loader = Mock(side_effect=load)

    with ThreadPoolExecutor(
        max_workers=1
    ) as executor:

        leader = executor.submit(
            sf.run,
            "test:key",
            loader,
        )

        try:

            assert started.wait(timeout=3)

            with pytest.raises(
                SingleFlightTimeoutError
            ):

                sf.run(
                    "test:key",
                    loader,
                    timeout=0.05,
                )

            loader.assert_called_once()

        finally:

            release.set()

        assert leader.result(
            timeout=5
        ) == "执行成功"

    loader.assert_called_once()
