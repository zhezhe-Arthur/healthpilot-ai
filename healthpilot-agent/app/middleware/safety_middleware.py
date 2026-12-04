import json
from typing import Any
from contextvars import ContextVar
from contextlib import contextmanager

from langchain.agents.middleware import (
    AgentMiddleware,
    AgentState,
)
from langchain_core.messages import HumanMessage, AIMessage
from langgraph.runtime import Runtime
from pydantic import BaseModel

from app.guardrails.llm_guard import (
    GuardResult,
    check_input,
    check_output,
    guarded_call,
)

# ==========================================
# 当前请求的输入安全审查上下文
# ==========================================

# 保存当前请求已经通过安全审查的原始文本
# 默认 None，表示没有可以复用的审查结果
_approved_input: ContextVar[str | None] = ContextVar(
    "approved_input",
    default=None,
)


@contextmanager
def _approved_input_scope(user_text: str):
    """
    在当前业务执行范围内复用输入审查结果。

    只能由已经完成输入安全审查的
    Runtime 内部调用。
    """

    # 设置当前上下文中的已审查文本
    token = _approved_input.set(user_text)

    try:

        # 执行后续业务流程
        yield

    finally:

        # 无论执行成功还是发生异常
        # 都恢复之前的上下文
        _approved_input.reset(token)


class SafetyGuardException(Exception):
    """内容未通过安全审查。"""

    def __init__(
        self,
        stage: str,
        result: GuardResult,
    ):
        self.stage = stage
        self.result = result

        super().__init__(
            f"Safety guard: {stage}, {result.decision}"
        )


class SafetyServiceException(Exception):
    """安全服务重试后仍然不可用。"""

    def __init__(self, stage: str):
        self.stage = stage

        super().__init__(
            f"Safety service unavailable: {stage}"
        )

def require_input_pass(user_text: str) -> None:
    """
    执行输入安全审查。

    只有 PASS 才允许继续执行。
    Runtime 和 SafetyMiddleware 共用此函数。
    """

    # 调用安全模型，保留原有重试机制
    result = guarded_call(
        check_input,
        user_text,
    )

    # 服务异常或无效安全结果
    if (
        result is None
        or result.error
        or result.safety == "UNKNOWN"
    ):
        raise SafetyServiceException(
            stage="input"
        )

    # REVIEW 和 REJECT 均不允许继续执行业务
    if result.decision != "PASS":

        raise SafetyGuardException(
            stage="input",
            result=result,
        )


def require_output_pass(user_text: str, assistant_text: str) -> None:
    """Agent 输出与 Runtime 澄清问题共用既有输出审查。"""
    result = guarded_call(check_output, user_text, assistant_text)
    if result is None:
        raise SafetyServiceException(stage="output")
    if result.decision != "PASS":
        raise SafetyGuardException(stage="output", result=result)


class SafetyMiddleware(AgentMiddleware):
    """公共安全护栏中间件。"""

    def __init__(
        self,
        structured_output: bool = False,
    ):
        super().__init__()

        self.structured_output = structured_output

    @staticmethod
    def _get_user_text(state: AgentState) -> str:

        for message in reversed(
            state.get("messages", [])
        ):
            if isinstance(message, HumanMessage):

                if isinstance(message.content, str):
                    return message.content

                return json.dumps(
                    message.content,
                    ensure_ascii=False,
                )

        return ""

    def _get_output_text(
        self,
        state: AgentState,
    ) -> str:

        # 结构化输出
        if self.structured_output:

            response = state.get(
                "structured_response"
            )

            if response is None:
                return ""

            if isinstance(response, BaseModel):
                return response.model_dump_json(
                    by_alias=True
                )

            return json.dumps(
                response,
                ensure_ascii=False,
            )

        # 自然语言输出
        for message in reversed(
            state.get("messages", [])
        ):
            if isinstance(message, HumanMessage):
                break

            if isinstance(message, AIMessage):

                if message.tool_calls:
                    continue

                if isinstance(message.content, str):
                    return message.content

                return json.dumps(
                    message.content,
                    ensure_ascii=False,
                )

        return ""

    def before_agent(
            self,
            state: AgentState,
            runtime: Runtime,
    ) -> dict[str, Any] | None:

        # 获取当前 Agent 实际接收的用户文本
        user_text = self._get_user_text(state)

        # 获取当前上下文已经审查过的文本
        approved_text = _approved_input.get()

        # 只有文本完全一致时，才允许复用审查结果
        if (
                approved_text is not None
                and approved_text == user_text
        ):
            # 相同文本已经通过 Runtime 入口审查
            # 无需再次调用 Qwen3Guard
            return None

        # 没有可复用的结果，或输入内容发生变化
        # 必须正常执行输入安全审查
        require_input_pass(user_text)

        return None

    def after_agent(
        self,
        state: AgentState,
        runtime: Runtime,
    ) -> dict[str, Any] | None:

        user_text = self._get_user_text(state)

        assistant_text = self._get_output_text(
            state
        )

        require_output_pass(user_text, assistant_text)

        return None
