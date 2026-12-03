from uuid import uuid4

from langgraph.checkpoint.memory import InMemorySaver

# 1. 公共 Checkpointer 实例
# 整个 Python 进程复用同一个实例
health_checkpointer = InMemorySaver()

# 2. 创建新的会话 ID

def create_thread_id() -> str:
    """
    为新的健康咨询会话生成唯一标识。

    uuid4 用于降低不同会话发生 ID 冲突的概率。
    """

    return str(uuid4())


# 3. 构造会话配置
def build_thread_config(
    thread_id: str,
) -> dict:
    """
    构造 LangGraph Checkpointer 会话配置。

    相同 thread_id 对应相同会话状态。
    不同 thread_id 对应独立会话状态。
    """

    # 验证会话标识类型
    if not isinstance(thread_id, str):
        raise ValueError(
            "thread_id 必须是字符串"
        )

    # 去除首尾空格
    thread_id = thread_id.strip()

    # 不允许空会话标识
    if not thread_id:
        raise ValueError(
            "thread_id 不能为空"
        )

    # 限制标识长度
    if len(thread_id) > 128:
        raise ValueError(
            "thread_id 长度不能超过128字符"
        )

    # 返回 LangGraph 所需的配置结构
    return {
        "configurable": {
            "thread_id": thread_id,
        }
    }