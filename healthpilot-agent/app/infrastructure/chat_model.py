"""在实际生成边界统一保护 LangChain 同步、异步和流式调用。"""
from contextlib import aclosing, closing

from langchain_openai import ChatOpenAI

from app.infrastructure.concurrency import deepseek_limiter


class LimitedChatOpenAI(ChatOpenAI):
    """所有实例及 bind/tools/structured-output 包装共享 DeepSeek 容量。"""

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        with deepseek_limiter.slot():
            return super()._generate(messages, stop=stop, run_manager=run_manager, **kwargs)

    def _stream(self, messages, stop=None, run_manager=None, **kwargs):
        # 名额覆盖整个响应迭代，不能在仅创建生成器时就释放。
        with deepseek_limiter.slot():
            with closing(super()._stream(messages, stop=stop, run_manager=run_manager, **kwargs)) as stream:
                yield from stream

    async def _agenerate(self, messages, stop=None, run_manager=None, **kwargs):
        async with deepseek_limiter.async_slot():
            return await super()._agenerate(messages, stop=stop, run_manager=run_manager, **kwargs)

    async def _astream(self, messages, stop=None, run_manager=None, **kwargs):
        async with deepseek_limiter.async_slot():
            async with aclosing(super()._astream(messages, stop=stop, run_manager=run_manager, **kwargs)) as stream:
                async for chunk in stream:
                    yield chunk
