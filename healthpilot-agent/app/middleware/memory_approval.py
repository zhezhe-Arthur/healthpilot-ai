import json

from collections.abc import Callable
from uuid import uuid4

from langchain.agents.middleware import AgentMiddleware
from langchain.tools.tool_node import ToolCallRequest
from langchain_core.messages import AIMessage, ToolMessage

from langgraph.types import Command, interrupt

from pydantic import ValidationError

from app.runtime_context import EnvironmentToolContext

from app.schemas.agent_approval import (
    AgentApprovalRequest,
    AgentResumeRequest,
    ApprovalInterruptPayload,
    MemoryChangeData,
    MemoryChangeProposal,
)

from app.tools.memory.approval_tools import (
    MemoryChangeToolInput,
)

from app.middleware.safety_middleware import (
    require_output_pass,
)

from app.services.long_term_memory import (
    MemoryReadLimitError,
)

from app.infrastructure.java_business_client import (
    JavaBusinessClientError,
)


MEMORY_APPROVAL_TOOL = "propose_memory_change"


class MemoryApprovalStateError(RuntimeError):
    """人工审批状态不一致。"""


class MemoryApprovalMiddleware(AgentMiddleware):
    """长期记忆人工审批中间件。"""

    # 1. 工具调用拦截
    def wrap_tool_call(
        self,
        request: ToolCallRequest,
        handler: Callable[
            [ToolCallRequest],
            ToolMessage | Command,
        ],
    ) -> ToolMessage | Command:

        # 非审批工具正常执行
        if request.tool_call["name"] != MEMORY_APPROVAL_TOOL:
            return handler(request)

        context = request.runtime.context

        if not isinstance(
            context,
            EnvironmentToolContext,
        ):
            return self._result(
                request,
                "unavailable",
                "人工审批上下文不可用",
            )

        # 2. 判断是否正在恢复审批
        resume_context = context.memory_approval_resume

        if resume_context is not None:

            return self._resume(
                request,
                context,
            )

        # 3. 首次提出审批申请
        return self._prepare_approval(
            request,
            context,
        )

    # 4. 检查是否是独立的工具调用
    @staticmethod
    def _is_single_call(
        request: ToolCallRequest,
    ) -> bool:

        messages = request.state.get(
            "messages",
            [],
        )

        if not messages:
            return False

        message = messages[-1]

        if not isinstance(message, AIMessage):
            return False

        if len(message.tool_calls) != 1:
            return False

        return (
            message.tool_calls[0]["id"]
            == request.tool_call["id"]
            and message.tool_calls[0]["name"]
            == MEMORY_APPROVAL_TOOL
        )

    # 5. 构造长期记忆候选数据
    @staticmethod
    def _build_memory(
        arguments: MemoryChangeToolInput,
    ) -> MemoryChangeData:

        return MemoryChangeData(
            category=arguments.category,
            memory_key=arguments.memory_key,
            content=arguments.content,
            source="USER_STATEMENT",
            observed_date=arguments.observed_date,
        )

    # 6. 首次创建审批申请
    def _prepare_approval(
        self,
        request: ToolCallRequest,
        context: EnvironmentToolContext,
    ) -> ToolMessage:

        if not self._is_single_call(request):

            return self._result(
                request,
                "invalid_call",
                "请独立提交一条长期记忆修改申请",
            )

        if (
            context.memory_reader is None
            or not context.memory_approval_user_text
        ):

            return self._result(
                request,
                "unavailable",
                "暂时无法创建长期记忆修改申请",
            )

        if not context.budget.claim("memory_approval"):

            return self._result(
                request,
                "limit_reached",
                "本轮只能提交一条长期记忆修改申请",
            )

        # 7. 验证大模型提供的参数
        try:

            arguments = MemoryChangeToolInput.model_validate(
                request.tool_call["args"]
            )

            memory = self._build_memory(arguments)

        except ValidationError:

            return self._result(
                request,
                "invalid_arguments",
                "长期记忆修改参数不合法",
            )

        # 8. 检查原文证据
        user_text = context.memory_approval_user_text

        if (
            not arguments.evidence.strip()
            or arguments.evidence not in user_text
        ):

            return self._result(
                request,
                "invalid_evidence",
                "无法从当前用户输入确认记忆来源",
            )

        # 9. 查询数据库现有记忆
        try:

            existing = context.memory_reader.find_by_key(
                memory.memory_key
            )

        except (
            MemoryReadLimitError,
            JavaBusinessClientError,
            ValueError,
        ):

            return self._result(
                request,
                "unavailable",
                "无法确认当前长期记忆状态",
            )

        # 10. 默认新增
        target_id = None
        target_version = None

        if existing is not None:

            # 当前阶段仅允许修改用户本人陈述
            if existing.source != "USER_STATEMENT":

                return self._result(
                    request,
                    "protected_memory",
                    "该记忆需要通过专门的管理流程修改",
                )

            if existing.category != memory.category:

                return self._result(
                    request,
                    "category_conflict",
                    "记忆分类与已有记录不一致",
                )

            existing_date = (
                existing.observed_date.isoformat()
                if existing.observed_date is not None
                else None
            )

            # 完全相同则无须审批
            if (
                existing.content == memory.content
                and existing_date == memory.observed_date
            ):

                return self._result(
                    request,
                    "no_change",
                    "已有相同的长期记忆，无须重复保存",
                )

            target_id = existing.id
            target_version = existing.version

        # 11. 安全审查
        # interrupt 前必须审查候选内容
        require_output_pass(
            user_text,
            memory.model_dump_json(
                by_alias=True,
            ),
        )

        # 12. 生成正式审批申请
        proposal = AgentApprovalRequest(
            proposal_id=str(uuid4()),
            decision_type="MEMORY_CHANGE",
            memory_change=MemoryChangeProposal(
                memory=memory,
                target_id=target_id,
                target_version=target_version,
            ),
        )

        payload = ApprovalInterruptPayload(
            approval_request=proposal,
            tool_call_id=request.tool_call["id"],
            evidence=arguments.evidence,
        )

        # 13. 暂停 Agent
        interrupt(
            payload.model_dump(
                mode="json",
                by_alias=True,
            )
        )

        # 不允许没有可信恢复上下文的直接恢复
        raise MemoryApprovalStateError(
            "审批恢复缺少可信上下文"
        )

    # 14. 从人工审批状态恢复
    def _resume(
        self,
        request: ToolCallRequest,
        context: EnvironmentToolContext,
    ) -> ToolMessage:

        resume = context.memory_approval_resume

        if resume is None:

            raise MemoryApprovalStateError(
                "缺少审批恢复上下文"
            )

        # 本轮恢复完成后不允许再次提出审批申请
        if resume.delivered.is_set():

            return self._result(
                request,
                "limit_reached",
                "本轮审批已经处理，请勿重复提交",
            )

        payload = resume.payload
        decision = resume.decision

        # 15. 检查原始工具调用身份
        if (
            not self._is_single_call(request)
            or request.tool_call["id"]
            != payload.tool_call_id
        ):

            raise MemoryApprovalStateError(
                "审批工具调用不一致"
            )

        # 16. 检查会话身份
        thread_id = request.runtime.config.get(
            "configurable",
            {},
        ).get("thread_id")

        if thread_id != decision.thread_id:

            raise MemoryApprovalStateError(
                "审批会话不一致"
            )

        # 17. 检查审批申请身份
        if (
            decision.proposal_id
            != payload.approval_request.proposal_id
        ):

            raise MemoryApprovalStateError(
                "审批申请不一致"
            )

        # 18. 检查恢复前后的工具参数
        try:

            arguments = MemoryChangeToolInput.model_validate(
                request.tool_call["args"]
            )

            memory = self._build_memory(arguments)

        except ValidationError:

            raise MemoryApprovalStateError(
                "审批恢复参数不合法"
            ) from None

        if (
            memory
            != payload.approval_request.memory_change.memory
            or arguments.evidence != payload.evidence
        ):

            raise MemoryApprovalStateError(
                "审批内容发生变化"
            )

        # 19. 恢复原来暂停的 interrupt
        resumed_value = interrupt(
            payload.model_dump(
                mode="json",
                by_alias=True,
            )
        )

        # 20. 验证恢复值
        try:

            received = AgentResumeRequest.model_validate(
                resumed_value
            )

        except ValidationError:

            raise MemoryApprovalStateError(
                "审批结果格式不合法"
            ) from None

        if received != decision:

            raise MemoryApprovalStateError(
                "审批结果与可信记录不一致"
            )

        # 21. 构造工具执行结果
        messages = {
            "APPROVED": "长期记忆已经确认并保存",
            "REJECTED": "用户拒绝修改长期记忆",
            "EXPIRED": "长期记忆审批已经过期",
            "STALE": "原记忆状态发生变化，修改未执行",
        }

        result = self._result(
            request,
            decision.status,
            messages[decision.status],
        )

        # 只表示审批结果已交付工具，
        # 不表示整个 Agent 已完成执行
        resume.delivered.set()

        return result

    # 22. 构造标准工具消息
    @staticmethod
    def _result(
        request: ToolCallRequest,
        status: str,
        message: str,
    ) -> ToolMessage:

        return ToolMessage(
            name=MEMORY_APPROVAL_TOOL,
            tool_call_id=request.tool_call["id"],
            content=json.dumps(
                {
                    "status": status,
                    "message": message,
                },
                ensure_ascii=False,
            ),
        )