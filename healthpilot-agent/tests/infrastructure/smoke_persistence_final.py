"""
HealthPilot AI Python 持久化模块最终集中测试。

测试范围：
1. 正式数据库连接池及 Checkpointer。
2. 安全 Checkpoint 持久化与恢复。
3. 未提交 Checkpoint 的状态隔离。
4. PendingClarification 持久化与恢复。
5. 安全状态提交后的待澄清状态清理。
6. 事务回滚。
7. 缺失安全指针时的安全保护。
8. 数据库连接池资源释放。

仅用于本地开发环境。
不调用真实大模型，不使用真实健康数据。
"""

import sys
import traceback

from uuid import uuid4
from typing import TypedDict
from unittest.mock import patch

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from langgraph.graph import StateGraph, START, END

from app.infrastructure.checkpoint_pool import (
    open_persistent_checkpointer,
)

from app.memory.safe_checkpoint_repository import (
    SafeCheckpointRepository,
)

from app.memory.safe_checkpoint import (
    SafeCheckpointRegistry,
    prepare_safe_execution,
    invoke_checkpointed_agent,
    commit_agent_checkpoint,
    get_session_lock,
)

from app.memory.clarification import (
    PendingClarification,
)


# 1. 测试状态结构
class TestState(TypedDict, total=False):

    count: int
    tick: int


# 2. 测试结果统计
class TestReport:

    def __init__(self):

        self.passed = 0
        self.stage = "初始化"

    def start(self, stage):

        self.stage = stage

        print(f"\n[TEST] {stage}")

    def check(self, condition, message):

        if not condition:

            raise AssertionError(message)

        self.passed += 1

        print(f"[PASS] {message}")


# 3. 创建模拟 Agent
def create_test_agent(checkpointer):

    def step(state: TestState):

        return {
            "count": state.get("count", 0) + 1
        }

    builder = StateGraph(TestState)

    builder.add_node("step", step)

    builder.add_edge(START, "step")

    builder.add_edge("step", END)

    return builder.compile(
        checkpointer=checkpointer
    )


# 4. 创建正式安全状态注册表
def create_registry(engine):

    repository = SafeCheckpointRepository(
        engine
    )

    registry = SafeCheckpointRegistry(
        repository=repository
    )

    return registry


# 5. 创建待澄清测试数据
def create_pending(checkpoint):

    return PendingClarification(

        messages=(
            ("user", "模拟测试消息"),
            ("assistant", "请补充模拟测试信息"),
        ),

        checkpoint_id=checkpoint.checkpoint_id,

        checkpoint_ns=checkpoint.checkpoint_ns,
    )


# 6. 获取普通会话配置
def create_thread_config(thread_id):

    return {
        "configurable": {
            "thread_id": thread_id,
        }
    }


# 7. 验证安全状态
def check_safe_state(
    report,
    agent,
    registry,
    thread_id,
    expected_count,
):

    with get_session_lock(thread_id):

        config = prepare_safe_execution(
            agent,
            thread_id,
            registry=registry,
        )

        snapshot = agent.get_state(config)

        report.check(

            snapshot.values.get("count")
            == expected_count,

            f"安全状态 count = {expected_count}",
        )

        report.check(

            not snapshot.next
            and not snapshot.tasks,

            "安全 Checkpoint 已完整执行",
        )

        return snapshot


# 8. 验证连接池归还
def check_pool(report, engine):

    checked_out = engine.pool.checkedout()

    report.check(

        checked_out == 0,

        "所有数据库连接均已归还连接池",
    )


# 9. 清理临时测试数据
def cleanup(engine, thread_ids):

    tables = (

        "agent_pending_clarifications",

        "agent_safe_checkpoints",

        "checkpoint_writes",

        "checkpoint_blobs",

        "checkpoints",
    )

    transactional_engine = (
        engine.execution_options(
            isolation_level="READ COMMITTED"
        )
    )

    with transactional_engine.begin() as connection:

        for thread_id in thread_ids:

            for table in tables:

                connection.execute(

                    text(
                        f"""
                        DELETE FROM `{table}`
                        WHERE thread_id = :thread_id
                        """
                    ),

                    {
                        "thread_id": thread_id
                    },
                )

    print("[PASS] 临时测试数据已清理")


# 10. 验证临时数据是否全部删除
def verify_cleanup(engine, thread_ids):

    tables = (

        "agent_pending_clarifications",

        "agent_safe_checkpoints",

        "checkpoint_writes",

        "checkpoint_blobs",

        "checkpoints",
    )

    with engine.connect() as connection:

        for thread_id in thread_ids:

            for table in tables:

                count = connection.execute(

                    text(
                        f"""
                        SELECT COUNT(*)
                        FROM `{table}`
                        WHERE thread_id = :thread_id
                        """
                    ),

                    {
                        "thread_id": thread_id
                    },

                ).scalar_one()

                if count != 0:

                    raise AssertionError(
                        f"{table} 存在残留测试数据"
                    )

    print("[PASS] 无残留测试数据")


# 11. 第一阶段：创建持久化状态
def phase_one(report, thread_id):

    report.start("正式数据库连接池初始化")

    with open_persistent_checkpointer() as resources:

        engine = resources.engine

        checkpointer = resources.checkpointer

        report.check(

            engine is not None,

            "正式数据库 Engine 初始化成功",
        )

        report.check(

            checkpointer is not None,

            "正式 Checkpointer 初始化成功",
        )

        agent = create_test_agent(
            checkpointer
        )

        registry = create_registry(
            engine
        )

        # 11.1 检查新会话
        report.start("检查新会话")

        report.check(

            registry.get(thread_id) is None,

            "新会话不存在安全 Checkpoint",
        )

        report.check(

            registry.clarifications.get(thread_id)
            is None,

            "新会话不存在待澄清状态",
        )

        # 11.2 首轮执行
        report.start("Agent 首轮执行")

        with get_session_lock(thread_id):

            config = prepare_safe_execution(

                agent,

                thread_id,

                registry=registry,
            )

            result, completed = (
                invoke_checkpointed_agent(

                    agent,

                    {"count": 0},

                    config=config,
                )
            )

            report.check(

                result["count"] == 1,

                "首轮执行 count = 1",
            )

            # 11.3 提交安全状态
            report.start("提交首轮安全 Checkpoint")

            first_safe = commit_agent_checkpoint(

                agent,

                thread_id,

                checkpoint=completed,

                registry=registry,
            )

        report.check(

            registry.get(thread_id) == first_safe,

            "首轮安全指针已持久化",
        )

        check_safe_state(

            report,

            agent,

            registry,

            thread_id,

            expected_count=1,
        )

        # 11.4 执行未经安全确认的状态
        report.start("创建未提交的物理 Checkpoint")

        with get_session_lock(thread_id):

            config = prepare_safe_execution(

                agent,

                thread_id,

                registry=registry,
            )

            result, unsafe_checkpoint = (
                invoke_checkpointed_agent(

                    agent,

                    {"tick": 100},

                    config=config,
                )
            )

        report.check(

            result["count"] == 2,

            "未提交执行 count = 2",
        )

        unsafe_id = unsafe_checkpoint[
            "config"
        ]["configurable"]["checkpoint_id"]

        report.check(

            unsafe_id != first_safe.checkpoint_id,

            "未提交状态拥有独立 Checkpoint ID",
        )

        physical_snapshot = agent.get_state(

            unsafe_checkpoint["config"]
        )

        report.check(

            physical_snapshot.values.get("tick")
            == 100,

            "未提交状态已写入物理 Checkpoint",
        )

        # 11.5 验证安全状态未被覆盖
        report.start("验证未提交状态隔离")

        report.check(

            registry.get(thread_id) == first_safe,

            "未提交状态没有覆盖安全指针",
        )

        snapshot = check_safe_state(

            report,

            agent,

            registry,

            thread_id,

            expected_count=1,
        )

        report.check(

            "tick" not in snapshot.values,

            "安全状态不包含未提交数据",
        )

        # 11.6 保存待澄清状态
        report.start("保存待澄清状态")

        pending = create_pending(
            first_safe
        )

        registry.clarifications.save(

            thread_id,

            pending,
        )

        report.check(

            registry.clarifications.get(thread_id)
            == pending,

            "待澄清消息及安全锚点保存成功",
        )

        # 11.7 检查连接池
        report.start("检查第一阶段连接归还")

        check_pool(report, engine)

        old_pool = engine.pool

    report.check(

        engine.pool is not old_pool,

        "第一阶段连接池已执行 dispose",
    )

    return first_safe, pending


# 12. 第二阶段：重建连接池并恢复状态
def phase_two(
    report,
    thread_id,
    orphan_thread_id,
    first_safe,
    pending,
):

    report.start("重新初始化正式数据库连接池")

    with open_persistent_checkpointer() as resources:

        engine = resources.engine

        agent = create_test_agent(
            resources.checkpointer
        )

        registry = create_registry(
            engine
        )

        # 12.1 恢复安全状态
        report.start("恢复安全 Checkpoint")

        report.check(

            registry.get(thread_id) == first_safe,

            "连接池重建后安全指针保持一致",
        )

        snapshot = check_safe_state(

            report,

            agent,

            registry,

            thread_id,

            expected_count=1,
        )

        report.check(

            "tick" not in snapshot.values,

            "重建连接池后未恢复不安全数据",
        )

        # 12.2 恢复待澄清状态
        report.start("恢复待澄清状态")

        restored_pending = (
            registry.clarifications.get(thread_id)
        )

        report.check(

            restored_pending == pending,

            "待澄清消息完整恢复",
        )

        report.check(

            restored_pending.checkpoint_id
            == first_safe.checkpoint_id,

            "待澄清状态关联正确的安全 Checkpoint",
        )

        report.check(

            restored_pending.checkpoint_ns
            == first_safe.checkpoint_ns,

            "待澄清状态命名空间一致",
        )

        # 12.3 从安全状态继续执行
        report.start("从安全 Checkpoint 继续执行")

        with get_session_lock(thread_id):

            config = prepare_safe_execution(

                agent,

                thread_id,

                registry=registry,
            )

            result, completed = (
                invoke_checkpointed_agent(

                    agent,

                    {"tick": 200},

                    config=config,
                )
            )

            report.check(

                result["count"] == 2,

                "从 count = 1 继续执行，而非 count = 2",
            )

            report.check(

                result["tick"] == 200,

                "新执行状态正确",
            )

            report.check(

                registry.get(thread_id) == first_safe,

                "正式提交前安全指针保持不变",
            )

            # 12.4 模拟事务失败
            report.start("验证安全状态提交事务回滚")

            original_remove = (
                registry.clarifications
                .remove_in_transaction
            )

            def fail_after_delete(
                connection,
                target_thread_id,
            ):

                # 先执行真实 DELETE
                original_remove(
                    connection,
                    target_thread_id,
                )

                # 再模拟数据库异常
                raise SQLAlchemyError(
                    "模拟事务失败"
                )

            failed = False

            with patch.object(

                registry.clarifications,

                "remove_in_transaction",

                side_effect=fail_after_delete,

            ):

                try:

                    commit_agent_checkpoint(

                        agent,

                        thread_id,

                        checkpoint=completed,

                        registry=registry,
                    )

                except Exception as exc:

                    # 确认异常确实来自本次注入，
                    # 不将其他程序错误视为通过。
                    cause = exc

                    while cause is not None:

                        if (
                            isinstance(
                                cause,
                                SQLAlchemyError,
                            )
                            and str(cause)
                            == "模拟事务失败"
                        ):

                            failed = True

                            break

                        cause = cause.__cause__

                    if not failed:

                        raise

            report.check(

                failed,

                "成功触发模拟事务失败",
            )

            report.check(

                registry.get(thread_id) == first_safe,

                "事务回滚后原安全指针未被覆盖",
            )

            report.check(

                registry.clarifications.get(thread_id)
                == pending,

                "事务回滚后待澄清状态仍然存在",
            )

            # 12.5 正常提交
            report.start("正常提交新的安全 Checkpoint")

            second_safe = commit_agent_checkpoint(

                agent,

                thread_id,

                checkpoint=completed,

                registry=registry,
            )

        report.check(

            second_safe.checkpoint_id
            != first_safe.checkpoint_id,

            "安全 Checkpoint ID 已更新",
        )

        report.check(

            registry.get(thread_id) == second_safe,

            "新的安全指针已持久化",
        )

        report.check(

            registry.clarifications.get(thread_id)
            is None,

            "提交安全状态后待澄清记录自动清除",
        )

        check_safe_state(

            report,

            agent,

            registry,

            thread_id,

            expected_count=2,
        )

        # 12.6 验证缺失安全指针的保护机制
        report.start("验证缺失安全指针保护")

        with get_session_lock(orphan_thread_id):

            config = create_thread_config(
                orphan_thread_id
            )

            result = agent.invoke(

                {"count": 0},

                config=config,
            )

            report.check(

                result["count"] == 1,

                "创建没有安全指针的物理 Checkpoint",
            )

            report.check(

                registry.get(orphan_thread_id)
                is None,

                "物理 Checkpoint 未被自动确认为安全",
            )

            rejected = False

            try:

                prepare_safe_execution(

                    agent,

                    orphan_thread_id,

                    registry=registry,
                )

            except RuntimeError as exc:

                if (
                    "缺少可信安全状态指针"
                    not in str(exc)
                ):

                    raise

                rejected = True

            report.check(

                rejected,

                "拒绝恢复缺少安全指针的物理状态",
            )

            report.check(

                resources.checkpointer.get_tuple(config)
                is not None,

                "异常保护没有误删除物理 Checkpoint",
            )

        # 12.7 验证删除安全状态
        report.start("验证安全状态及待澄清状态删除")

        with get_session_lock(thread_id):

            registry.clarifications.save(

                thread_id,

                create_pending(second_safe),
            )

            report.check(

                registry.clarifications.get(thread_id)
                is not None,

                "重新创建待澄清状态成功",
            )

            registry.remove(thread_id)

            report.check(

                registry.get(thread_id) is None,

                "安全指针删除成功",
            )

            report.check(

                registry.clarifications.get(thread_id)
                is None,

                "待澄清状态同步删除成功",
            )

            report.check(

                resources.checkpointer.get_tuple(
                    create_thread_config(thread_id)
                ) is not None,

                "删除安全指针未误删物理 Checkpoint",
            )

        # 12.8 检查连接归还
        report.start("检查第二阶段连接归还")

        check_pool(report, engine)

        old_pool = engine.pool

    report.check(

        engine.pool is not old_pool,

        "第二阶段连接池已执行 dispose",
    )


# 13. 主测试入口
def run():

    print("=" * 65)

    print("HealthPilot AI Python 持久化模块最终集中测试")

    print("=" * 65)

    report = TestReport()

    # 使用临时 UUID，避免接触真实会话
    thread_id = str(uuid4())

    orphan_thread_id = str(uuid4())

    thread_ids = (

        thread_id,

        orphan_thread_id,
    )

    print(f"\n主测试会话：{thread_id}")

    print(f"异常测试会话：{orphan_thread_id}")

    failed = False

    try:

        # 第一阶段：创建持久化状态
        first_safe, pending = phase_one(

            report,

            thread_id,
        )

        # 第二阶段：重新创建资源并恢复
        phase_two(

            report,

            thread_id,

            orphan_thread_id,

            first_safe,

            pending,
        )

    except Exception as exc:

        failed = True

        print("\n" + "=" * 65)

        print("[FAIL] 持久化模块测试失败")

        print(f"失败阶段：{report.stage}")

        print(f"异常类型：{type(exc).__name__}")

        print(f"异常详情：{exc}")

        traceback.print_exc()

        print("=" * 65)

    finally:

        # 无论测试成功还是失败，都尝试清理
        print("\n[TEST] 清理临时测试数据")

        try:

            with open_persistent_checkpointer() as resources:

                cleanup(

                    resources.engine,

                    thread_ids,
                )

                verify_cleanup(

                    resources.engine,

                    thread_ids,
                )

                check_pool(

                    report,

                    resources.engine,
                )

        except Exception as exc:

            failed = True

            print("[FAIL] 测试数据清理失败")

            print(f"异常详情：{exc}")

            traceback.print_exc()

    # 输出最终测试结果
    print("\n" + "=" * 65)

    print(f"已通过断言数量：{report.passed}")

    if failed:

        print("[FAIL] Python 持久化模块最终测试未通过")

        print("=" * 65)

        return 1

    print("[PASS] Python 持久化模块最终集中测试全部通过")

    print("=" * 65)

    return 0


if __name__ == "__main__":

    sys.exit(run())