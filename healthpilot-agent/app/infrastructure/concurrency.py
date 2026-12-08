
import logging
import math
import time

from contextlib import asynccontextmanager, contextmanager
from threading import BoundedSemaphore
from typing import AsyncIterator, Iterator

import anyio

from app.config import settings


logger = logging.getLogger(__name__)


# 1. 模型并发异常

class ModelConcurrencyError(RuntimeError):
    """
    模型服务并发容量不足。

    在规定时间内无法获得执行名额时抛出。
    """

    def __init__(self, model_name: str):

        self.model_name = model_name

        super().__init__(
            f"{model_name} 模型服务繁忙"
        )



# 2. 通用模型并发限制器

class ModelConcurrencyLimiter:
    """
    基于 BoundedSemaphore 实现的
    进程内模型并发限制器，同步与异步入口共用容量。

    职责：

    1. 限制同时执行的任务数量。
    2. 限制获取模型名额的等待时间（不限制 API 入口排队）。
    3. 执行结束后自动释放名额。
    4. 执行异常时仍然释放名额。
    """

    def __init__(
        self,
        name: str,
        max_concurrency: int,
        queue_timeout: float,
    ):

        # 参数合法性校验
        if type(max_concurrency) is not int or max_concurrency < 1:
            raise ValueError(
                "并发容量必须大于等于1"
            )

        if (
            isinstance(queue_timeout, bool)
            or not isinstance(queue_timeout, (int, float))
            or not math.isfinite(queue_timeout)
            or queue_timeout <= 0
        ):
            raise ValueError(
                "排队超时时间必须大于0"
            )

        # 保存配置
        self.name = name

        self.max_concurrency = (
            max_concurrency
        )

        self.queue_timeout = queue_timeout

        # 创建有界信号量
        self._semaphore = BoundedSemaphore(
            max_concurrency
        )

    # 3. 获取并释放执行名额
    @contextmanager
    def slot(self) -> Iterator[None]:
        """
        获取一个模型执行名额。

        使用方式：

        with limiter.slot():
            model.invoke(...)

        无论模型执行成功还是失败，
        都必须释放已获取的名额。
        """

        # 尝试获取执行名额
        acquired = self._semaphore.acquire(
            timeout=self.queue_timeout
        )

        # 超过等待时间仍然没有可用名额
        if not acquired:

            logger.warning(
                "模型并发排队超时：model=%s",
                self.name,
            )

            # 没有获得名额，不执行 release
            raise ModelConcurrencyError(
                self.name
            )

        try:

            # 将执行权交给调用方
            yield

        finally:

            # 无论调用成功、失败或抛出异常，
            # 均释放已经获得的名额
            self._semaphore.release()

    @asynccontextmanager
    async def async_slot(self) -> AsyncIterator[None]:
        """异步模型入口共享同一信号量，取消等待不会遗留后台获取任务。"""
        deadline = time.monotonic() + self.queue_timeout
        while not self._semaphore.acquire(blocking=False):
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                logger.warning("模型并发排队超时：model=%s", self.name)
                raise ModelConcurrencyError(self.name)
            # 不阻塞事件循环，也不在线程池内排队获取信号量。
            await anyio.sleep(min(0.01, remaining))
        try:
            yield
        finally:
            self._semaphore.release()


# 4. 本地 Ollama 共享限制器

# Qwen 与 Qwen3Guard 如果使用同一推理服务，
# 就共享这个执行容量，避免争抢 GPU。

local_model_limiter = ModelConcurrencyLimiter(
    name="Local-Ollama",
    max_concurrency=(
        settings.local_model_max_concurrency
    ),
    queue_timeout=(
        settings.local_model_queue_timeout
    ),
)


# 5. DeepSeek 远程模型限制器

deepseek_limiter = ModelConcurrencyLimiter(
    name="DeepSeek",
    max_concurrency=(
        settings.deepseek_max_concurrency
    ),
    queue_timeout=(
        settings.deepseek_queue_timeout
    ),
)
