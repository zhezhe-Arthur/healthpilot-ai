
from langchain_openai import ChatOpenAI

from app.infrastructure.concurrency import (
    deepseek_limiter,
)


class LimitedChatOpenAI(ChatOpenAI):
    """
    带同步并发保护的 ChatOpenAI。

    继承 ChatOpenAI 原有功能，
    在底层同步模型生成入口增加并发限制。
    """

    def _generate(self, *args, **kwargs):
        """
        重写同步模型生成方法。

        1. 获取模型执行名额。
        2. 调用父类原有生成逻辑。
        3. 无论成功还是失败，都释放执行名额。
        """

        with deepseek_limiter.slot():

            return super()._generate(
                *args,
                **kwargs,
            )
