from langchain.tools import tool

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.user_memory import (
    MemoryCategory,
    MEMORY_KEY_PATTERN,
)


# 1. 大模型允许提供的工具参数
class MemoryChangeToolInput(BaseModel):

    model_config = ConfigDict(
        extra="forbid",
        strict=True,
        hide_input_in_errors=True,
    )

    category: MemoryCategory

    memory_key: str = Field(
        min_length=1,
        max_length=128,
        pattern=MEMORY_KEY_PATTERN,
    )

    content: str = Field(
        min_length=1,
        max_length=1000,
    )

    evidence: str = Field(
        min_length=1,
        max_length=1000,
    )

    observed_date: str | None = None


# 2. 注册长期记忆修改申请工具
@tool(args_schema=MemoryChangeToolInput)
def propose_memory_change(
    category: MemoryCategory,
    memory_key: str,
    content: str,
    evidence: str,
    observed_date: str | None = None,
) -> dict:
    """
    根据用户明确陈述的信息，
    提出新增或修改一条长期记忆的申请。

    category 为长期记忆分类。
    memory_key 为稳定的英文记忆编码。
    content 为拟保存的长期记忆内容。
    evidence 必须是当前用户原文中的连续文字。
    observed_date 为 YYYY-MM-DD 格式，
    无法确定时填写 null。

    不得编造健康事实。
    不得修改正式健康画像、正式目标或健康计划。
    不得删除长期记忆。

    本工具必须由人工审批中间件处理，
    不允许直接写入数据库。
    """

    raise RuntimeError(
        "长期记忆修改工具必须通过人工审批中间件执行"
    )


# 3. 工具注册列表
MEMORY_APPROVAL_TOOLS = [
    propose_memory_change,
]