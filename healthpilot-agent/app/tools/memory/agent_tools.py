import json
import logging

from langchain.tools import (
    tool,
    ToolRuntime,
)
from langchain_core.messages import HumanMessage

from app.runtime_context import (
    EnvironmentToolContext,
)
from app.schemas.user_memory import (
    MemoryCategory,
)
from app.services.long_term_memory import (
    MemoryReadLimitError,
)
from app.infrastructure.java_business_client import (
    JavaBusinessClientError,
)
from app.middleware.safety_middleware import (
    require_input_pass,
    SafetyGuardException,
    SafetyServiceException,
)


logger = logging.getLogger(__name__)


# 1. 对即将交给模型的记忆数据执行安全审查
def review_memory_result(
    runtime: ToolRuntime,
    data: dict,
) -> dict:

    user_text = ""

    for message in reversed(
        runtime.state.get("messages", [])
    ):

        if isinstance(message, HumanMessage):

            user_text = message.content

            break

    try:

        require_input_pass(
            json.dumps(
                {
                    "currentInput": user_text,
                    "longTermMemory": data,
                },
                ensure_ascii=False,
            )
        )

    except (
        SafetyGuardException,
        SafetyServiceException,
    ):

        return {
            "status": "review",
            "message": "长期记忆暂时无法安全使用",
        }

    return data


# 2. 分类查询长期记忆
@tool
def get_long_term_memories(
    runtime: ToolRuntime[EnvironmentToolContext],
    category: MemoryCategory | None = None,
    page: int = 0,
) -> dict:
    """
    查询当前用户已经确认的长期记忆。

    LIFESTYLE：生活习惯。
    PREFERENCE：个人偏好。
    HEALTH_CONSTRAINT：健康限制。
    SCHEDULE：时间安排。
    OTHER：其他长期信息。

    category为空时查询近期更新的记忆。
    page从0开始，每页最多8条。

    只读查询，不修改或保存任何信息。
    """

    context = runtime.context

    if (
        context is None
        or context.memory_reader is None
    ):

        return {
            "status": "unavailable",
            "message": "长期记忆查询服务不可用",
        }

    try:

        result = (
            context.memory_reader.list_memories(
                category=category,
                page=page,
                size=8,
            )
        )

        data = result.model_dump(
            mode="json",
            by_alias=True,
        )

        data["status"] = (
            "available"
            if result.memories
            else "empty"
        )

        return review_memory_result(
            runtime,
            data,
        )

    except MemoryReadLimitError:

        return {
            "status": "limit_reached",
            "message": "本轮长期记忆查询次数已达到限制",
        }

    except ValueError:

        return {
            "status": "invalid_query",
            "message": "长期记忆查询参数不合法",
        }

    except JavaBusinessClientError as exc:

        logger.warning(
            "长期记忆查询失败：%s",
            type(exc).__name__,
        )

        return {
            "status": "unavailable",
            "message": "暂时无法获取长期记忆",
        }


# 3. 精确查询长期记忆
@tool
def get_long_term_memory_by_key(
    memory_key: str,
    runtime: ToolRuntime[EnvironmentToolContext],
) -> dict:
    """
    根据已经掌握的稳定memoryKey，
    精确查询当前用户的一条已确认长期记忆。

    不得猜测编码或查询其他用户的数据。
    只读操作，不修改数据库。
    """

    context = runtime.context

    if (
        context is None
        or context.memory_reader is None
    ):

        return {
            "status": "unavailable",
            "message": "长期记忆查询服务不可用",
        }

    try:

        result = (
            context.memory_reader.find_by_key(
                memory_key
            )
        )

        if result is None:

            return {
                "status": "not_found",
                "message": "未找到有效的对应长期记忆",
            }

        data = {
            "status": "available",
            "memory": result.model_dump(
                mode="json",
                by_alias=True,
            ),
        }

        return review_memory_result(
            runtime,
            data,
        )

    except MemoryReadLimitError:

        return {
            "status": "limit_reached",
            "message": "本轮长期记忆查询次数已达到限制",
        }

    except ValueError:

        return {
            "status": "invalid_query",
            "message": "记忆编码不合法",
        }

    except JavaBusinessClientError as exc:

        logger.warning(
            "长期记忆精确查询失败：%s",
            type(exc).__name__,
        )

        return {
            "status": "unavailable",
            "message": "暂时无法获取长期记忆",
        }


# 4. 长期记忆工具注册列表
MEMORY_TOOLS = [

    get_long_term_memories,

    get_long_term_memory_by_key,

]