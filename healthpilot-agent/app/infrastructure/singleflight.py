
from concurrent.futures import Future
import math
from threading import Lock
from typing import Any, Callable, TypeVar, cast

T = TypeVar("T")


# 1. 自定义等待超时异常
class SingleFlightTimeoutError(TimeoutError):
    """等待共享任务执行结果超时。"""
    pass


# 2. SingleFlight 请求合并机制
class SingleFlight:

    def __init__(self):

        # 保存正在执行的任务
        # Key：任务标识
        # Value：用于共享执行结果的 Future
        self._inflight: dict[
            str, Future[Any]
        ] = {}

        # 保护共享任务字典
        self._lock = Lock()

    def run(
        self,
        key: str,
        loader: Callable[[], T],
        *,
        timeout: float = 5.0,
    ) -> T:
        """
        相同 Key 的并发请求共享执行结果。

        第一个请求：
            创建 Future，负责执行 loader。

        后续请求：
            等待 Future 的执行结果。
        """

        if not isinstance(key, str) or not key.strip():
            raise ValueError("任务 Key 不能为空")
        if not callable(loader):
            raise TypeError("loader 必须可调用")
        if (
            isinstance(timeout, bool)
            or not isinstance(timeout, (int, float))
            or not math.isfinite(timeout)
            or timeout <= 0
        ):
            raise ValueError(
                "等待时间必须大于0"
            )
        # 3. 判断任务是否已经存在
        with self._lock:
            future = self._inflight.get(key)
            # 如果不存在相同任务，当前线程负责执行
            is_leader = future is None

            if future is None:

                future = Future()

                self._inflight[key] = future

        # 到这里已经释放 Lock。不同 Key 可以并行执行。

        # 4. 后续请求等待执行结果
        if not is_leader:
            try:
                return cast(
                    T,
                    future.result(
                        timeout=timeout
                    ),
                )

            except TimeoutError as exc:

                # 如果 Future 已经完成，
                # 可能是 loader 自身抛出的超时。
                # 此时保留原始执行结果或异常。
                if future.done():
                    return cast(
                        T,
                        future.result(),
                    )

                raise SingleFlightTimeoutError(
                    "等待共享任务执行结果超时"
                ) from exc

        # 5. 第一个请求执行实际任务
        try:
            result = loader()
            # 通知所有等待线程
            # 任务已经成功完成
            future.set_result(result)

            return result

        except BaseException as exc:
            # 通知等待线程任务执行失败
            # 避免等待者一直等待结果
            future.set_exception(exc)
            # 保留原始异常
            raise

        finally:
            # 6. 删除已经完成的任务
            with self._lock:

                self._inflight.pop(
                    key,
                    None,
                )


# 7. 创建进程级共享实例
cache_singleflight = SingleFlight()
