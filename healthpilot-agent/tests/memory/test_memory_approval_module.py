"""真实 LangGraph、模拟模型及隔离的审批存储。"""

from dataclasses import replace
import json
import os
from unittest.mock import MagicMock, Mock
from uuid import uuid4

import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_openai import ChatOpenAI
from langgraph.checkpoint.memory import InMemorySaver

from app import runtime
from app.agent.health_agent import create_health_agent
from app.api.chat import to_chat_response
from app.guardrails.llm_guard import GuardResult
from app.infrastructure.service_auth import AuthenticatedContext
from app.memory.pending_interrupt_repository import InterruptStatus
from app.memory.pending_interrupt_repository import PendingInterruptStorageError
from app.memory.safe_checkpoint import SafeCheckpointRegistry
from app.middleware import safety_middleware as safety
from app.runtime_context import BusinessRequestContext
from app.schemas.agent_approval import AgentResumeAckRequest, AgentResumeRequest


TEXT = "请记住我偏好规律作息"


class ApprovalStore:
    """保存工作流记录，并在测试中模拟同一事务的两个写入。"""

    def __init__(self, registry):
        self.registry = registry
        self.rows = {}
        self.fail_complete = False

    def get(self, *, thread_id, user_id):
        return self.rows.get((user_id, thread_id))

    def save_waiting(self, *, record, user_id):
        assert self.get(thread_id=record.thread_id, user_id=user_id) is None
        assert isinstance(record.base_checkpoint_ns, str)
        self.rows[user_id, record.thread_id] = record

    def begin_resume(self, *, thread_id, user_id, proposal_id, decision_id, decision_version, decision_result):
        row = self.rows[user_id, thread_id]
        assert row.proposal_id == proposal_id
        if row.status == InterruptStatus.RESUMING:
            assert (row.decision_id, row.decision_version, row.decision_result) == (
                decision_id, decision_version, decision_result,
            )
        self.rows[user_id, thread_id] = replace(
            row, status=InterruptStatus.RESUMING, decision_id=decision_id,
            decision_version=decision_version, decision_result=decision_result,
        )

    def complete_resume(self, *, thread_id, user_id, proposal_id, decision_id, decision_version,
                        completed_checkpoint, resume_response):
        row = self.rows[user_id, thread_id]
        assert row.status == InterruptStatus.RESUMING
        assert (row.proposal_id, row.decision_id, row.decision_version) == (proposal_id, decision_id, decision_version)
        if self.fail_complete:
            raise RuntimeError("simulated commit failure")
        self.registry.commit(thread_id, completed_checkpoint.checkpoint_id, completed_checkpoint.checkpoint_ns)
        self.rows[user_id, thread_id] = replace(
            row, status=InterruptStatus.COMPLETED,
            completed_checkpoint_id=completed_checkpoint.checkpoint_id, resume_response=resume_response,
        )

    def acknowledge_completion(self, *, thread_id, user_id, proposal_id, decision_id, decision_version):
        row = self.rows[user_id, thread_id]
        assert row.status == InterruptStatus.COMPLETED
        assert (row.proposal_id, row.decision_id, row.decision_version) == (proposal_id, decision_id, decision_version)
        del self.rows[user_id, thread_id]
        return True


@pytest.fixture
def hitl(monkeypatch):
    guard = Mock(return_value=GuardResult(decision="PASS", safety="Safe", categories=[]))
    monkeypatch.setattr(safety, "guarded_call", guard)
    models = []
    calls = []

    def generate(_model, messages, **kwargs):
        calls.append(list(messages))
        return ChatResult(generations=[ChatGeneration(message=models.pop(0))])

    monkeypatch.setattr(ChatOpenAI, "_generate", generate)
    saver = InMemorySaver()
    registry = SafeCheckpointRegistry()
    store = ApprovalStore(registry)
    client = Mock()
    client.get_user_memory_by_key.return_value = None
    context = BusinessRequestContext(AuthenticatedContext("java", 7, "test", 0, 30, "grant.test.value"), client)
    return saver, registry, store, context, models, calls, guard


def proposal(call_id="proposal", evidence="偏好规律作息"):
    return AIMessage(content="", tool_calls=[{
        "name": "propose_memory_change",
        "args": {"category": "PREFERENCE", "memory_key": "sleep.preference",
                 "content": evidence, "evidence": evidence},
        "id": call_id,
    }])


def pause(hitl):
    saver, registry, store, context, models, calls, _ = hitl
    agent = create_health_agent(saver, enable_memory_hitl=True)
    models.append(proposal())
    thread = str(uuid4())
    waiting = runtime.run_health_chat(TEXT, agent, thread_id=thread, registry=registry,
                                      environment_context=context.make_environment_context(),
                                      pending_repository=store, user_id=7)
    assert waiting.status == "WAITING_APPROVAL"
    assert to_chat_response(waiting).model_dump(by_alias=True)["approval_request"]["proposalId"]
    assert registry.get(thread) is None
    assert store.get(thread_id=thread, user_id=7).status == InterruptStatus.WAITING_DECISION
    assert len(calls) == 1
    return thread, waiting.approval_request.proposal_id


def make_request(thread, proposal_id, status):
    return AgentResumeRequest(
        thread_id=thread, proposal_id=proposal_id, decision_id="42", decision_version=1,
        decision_type="MEMORY_CHANGE", status=status,
        result_reference={"resourceType": "USER_MEMORY", "memoryId": "43", "status": "ACTIVE", "version": 0}
        if status == "APPROVED" else None,
        resolved_at="2026-12-29T12:00:00Z",
    )


def resume(hitl, request, user_id=7):
    saver, registry, store, context, *_ = hitl
    agent = create_health_agent(saver, enable_memory_hitl=True)
    return runtime.resume_memory_approval(
        request, user_id=user_id, agent=agent, registry=registry,
        pending_repository=store, business_context=context,
    )


@pytest.mark.parametrize("status", ["APPROVED", "REJECTED", "EXPIRED", "STALE"])
def test_real_graph_resumes_original_interrupt_and_acks(hitl, status):
    thread, proposal_id = pause(hitl)
    saver, registry, store, context, models, calls, _ = hitl
    request = make_request(thread, proposal_id, status)
    models.extend([proposal("duplicate"), AIMessage(content="审批已处理。")])
    response = resume(hitl, request)
    assert response.response.data == "审批已处理。"
    assert len(calls) == 3
    assert [m.content for m in calls[-1] if isinstance(m, HumanMessage)] == [TEXT]
    results = [json.loads(m.content)["status"] for m in calls[-1] if isinstance(m, ToolMessage)]
    assert results == [status, "limit_reached"]
    context.java_client.get_user_memory_by_key.assert_called_once()
    record = store.get(thread_id=thread, user_id=7)
    assert registry.get(thread).checkpoint_id == record.completed_checkpoint_id
    assert resume(hitl, request) == response and len(calls) == 3
    for wrong in (replace_request(request, proposal_id=str(uuid4())), replace_request(request, decision_version=2)):
        with pytest.raises(runtime.ApprovalResumeConflict):
            resume(hitl, wrong)
    ack = AgentResumeAckRequest(thread_id=thread, proposal_id=proposal_id, decision_id="42", decision_version=1)
    wrong_ack = ack.model_copy(update={"decision_version": 2})
    with pytest.raises(runtime.ApprovalResumeConflict):
        runtime.acknowledge_memory_approval(wrong_ack, user_id=7, pending_repository=store)
    for _ in range(2):
        runtime.acknowledge_memory_approval(ack, user_id=7, pending_repository=store)
    assert store.get(thread_id=thread, user_id=7) is None
    agent = create_health_agent(saver, enable_memory_hitl=True)
    models.append(AIMessage(content="继续咨询。"))
    result = runtime.run_health_chat("健康咨询", agent, thread_id=thread, registry=registry,
                                     environment_context=context.make_environment_context(),
                                     pending_repository=store, user_id=7)
    assert result.status == "READY"


def replace_request(request, **fields):
    return request.model_copy(update=fields)


def test_pending_turn_blocks_new_work_and_replays_the_same_proposal(hitl):
    thread, proposal_id = pause(hitl)
    saver, registry, store, context, _, calls, _ = hitl
    agent = create_health_agent(saver, enable_memory_hitl=True)
    options = dict(thread_id=thread, registry=registry, health_agent=agent,
                   pending_repository=store, business_context=context)
    replayed = runtime.run_request(TEXT, **options)
    assert replayed.approval_request.proposal_id == proposal_id
    with pytest.raises(runtime.ApprovalResumeConflict):
        runtime.run_request("请生成健康计划", **options)
    with pytest.raises(runtime.ApprovalResumeConflict):
        resume(hitl, make_request(thread, proposal_id, "REJECTED"), user_id=8)
    assert len(calls) == 1


@pytest.mark.parametrize("existing_safe_turn", [False, True])
def test_orphaned_pause_is_recovered_without_replaying_agent(hitl, monkeypatch, existing_safe_turn):
    saver, registry, store, context, models, calls, _ = hitl
    thread = str(uuid4())
    agent = create_health_agent(saver, enable_memory_hitl=True)
    options = dict(thread_id=thread, registry=registry,
                   environment_context=context.make_environment_context(),
                   pending_repository=store, user_id=7)
    if existing_safe_turn:
        models.append(AIMessage(content="合成首次回复"))
        assert runtime.run_health_chat("首次咨询", agent, **options).status == "READY"
    base = registry.get(thread)

    models.append(proposal())
    with monkeypatch.context() as fault:
        fault.setattr(store, "save_waiting", Mock(side_effect=PendingInterruptStorageError("simulated crash window")))
        with pytest.raises(PendingInterruptStorageError):
            runtime.run_health_chat(TEXT, agent, **options)
    assert store.get(thread_id=thread, user_id=7) is None
    assert registry.get(thread) == base
    head = agent.get_state({"configurable": {"thread_id": thread}})
    original = head.tasks[0].interrupts[0].value["approvalRequest"]["proposalId"]
    call_count = len(calls)

    agent = create_health_agent(saver, enable_memory_hitl=True)
    with pytest.raises(runtime.ApprovalResumeConflict):
        runtime.run_health_chat("另一条消息", agent, **options)
    with monkeypatch.context() as fault:
        fault.setattr(runtime, "require_output_pass",
                      Mock(side_effect=runtime.SafetyServiceException(stage="output")))
        with pytest.raises(PendingInterruptStorageError):
            runtime.run_health_chat(TEXT, agent, **options)
    assert store.get(thread_id=thread, user_id=7) is None

    waiting = runtime.run_health_chat(TEXT, agent, **options)
    assert waiting.approval_request.proposal_id == original
    assert store.get(thread_id=thread, user_id=7).checkpoint_id == head.config["configurable"]["checkpoint_id"]
    assert len(calls) == call_count
    assert registry.get(thread) == base


def test_failed_completion_retries_from_original_pause(hitl):
    thread, proposal_id = pause(hitl)
    _, registry, store, _, models, calls, _ = hitl
    request = make_request(thread, proposal_id, "REJECTED")
    store.fail_complete = True
    models.append(AIMessage(content="第一次回复。"))
    with pytest.raises(RuntimeError, match="simulated commit failure"):
        resume(hitl, request)
    assert registry.get(thread) is None
    assert store.get(thread_id=thread, user_id=7).status == InterruptStatus.RESUMING
    store.fail_complete = False
    models.append(AIMessage(content="重新审查后的回复。"))
    assert resume(hitl, request).response.data == "重新审查后的回复。"
    assert len(calls) == 3


def test_rejected_resume_output_never_advances_safe_pointer(hitl, monkeypatch):
    thread, proposal_id = pause(hitl)
    _, registry, store, _, models, _, _ = hitl
    models.append(AIMessage(content="应被拒绝。"))
    monkeypatch.setattr(runtime, "require_output_pass",
                        Mock(side_effect=runtime.SafetyServiceException(stage="output")))
    with pytest.raises(runtime.SafetyServiceException):
        resume(hitl, make_request(thread, proposal_id, "REJECTED"))
    assert registry.get(thread) is None
    assert store.get(thread_id=thread, user_id=7).status == InterruptStatus.RESUMING


def test_update_intent_enters_approval_graph(hitl):
    saver, registry, store, context, models, _, _ = hitl
    text = "记录我的体重"
    models.append(proposal(evidence=text))
    result = runtime.run_request(
        text, thread_id=str(uuid4()), health_agent=create_health_agent(saver, enable_memory_hitl=True),
        registry=registry, business_context=context, pending_repository=store,
    )
    assert result.route.target.value == "UPDATE_HEALTH_INFO"
    assert result.status == "WAITING_APPROVAL"


def test_checkpoint_startup_refuses_missing_approval_storage():
    from sqlalchemy.exc import SQLAlchemyError
    from app.infrastructure import checkpoint_pool

    engine = MagicMock()
    connection = engine.connect.return_value.__enter__.return_value
    versions = Mock()
    versions.scalars.return_value = range(len(checkpoint_pool.PyMySQLSaver.MIGRATIONS))

    def read_schema(statement):
        if "agent_pending_interrupts" in statement:
            raise SQLAlchemyError("missing")
        return versions

    connection.exec_driver_sql.side_effect = read_schema
    with pytest.raises(checkpoint_pool.CheckpointPoolError):
        checkpoint_pool.verify_checkpoint_database(engine)


def test_http_resume_and_ack_require_owned_thread_and_delegation(hitl):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.api.chat import router
    from app.api.dependencies import require_chat_access, require_service_auth
    from app.api.exception_handlers import register_exception_handlers

    thread, proposal_id = pause(hitl)
    saver, registry, store, context, models, calls, _ = hitl
    app = FastAPI()
    register_exception_handlers(app)
    app.include_router(router)
    state = app.state
    state.thread_ownership_repository = Mock()
    state.thread_ownership_repository.create.return_value = False
    state.thread_ownership_repository.is_owner.side_effect = (
        lambda *, user_id, thread_id: user_id == 7 and thread_id == thread
    )
    state.pending_interrupt_repository = store
    state.safe_checkpoint_registry = registry
    state.health_agent = create_health_agent(saver, enable_memory_hitl=True)
    state.java_business_client = context.java_client
    state.environment_service = None
    payload = make_request(thread, proposal_id, "REJECTED").model_dump(by_alias=True)
    base = "/api/v1/agent"
    with TestClient(app) as http:
        assert http.post(base + "/resume", json=payload).status_code == 401
        identity = replace(context.auth_context, delegation_token=None)
        app.dependency_overrides[require_chat_access] = lambda: identity
        app.dependency_overrides[require_service_auth] = lambda: identity
        assert http.post(base + "/resume", json=payload).status_code == 403
        identity = replace(context.auth_context, user_id=8)
        assert http.post(base + "/resume", json=payload).status_code == 403
        reserved_turn = {"message": TEXT, "initial_thread_id": thread}
        assert http.post(base + "/chat", json=reserved_turn).status_code == 403
        identity = context.auth_context
        assert http.post(base + "/resume", json={**payload, "threadId": str(uuid4())}).status_code == 403
        assert http.post(base + "/resume", json={**payload, "proposalId": str(uuid4())}).status_code == 409
        pending = http.post(base + "/chat", json={"message": TEXT, "thread_id": thread})
        assert pending.status_code == 200
        assert pending.json()["approval_request"]["proposalId"] == proposal_id
        repeated_first = http.post(base + "/chat", json=reserved_turn)
        assert repeated_first.status_code == 200
        assert repeated_first.json()["approval_request"]["proposalId"] == proposal_id
        assert http.post(base + "/chat", json={"message": "其他请求", "thread_id": thread}).status_code == 409
        ack = {key: payload[key] for key in ("threadId", "proposalId", "decisionId", "decisionVersion")}
        assert http.post(base + "/resume/ack", json=ack).status_code == 409
        assert len(calls) == 1
        models.append(AIMessage(content="审批已拒绝。"))
        result = http.post(base + "/resume", json=payload)
        assert result.status_code == 200
        assert result.json()["decisionId"] == payload["decisionId"]
        assert result.json()["response"]["data"] == "审批已拒绝。"
        assert http.post(base + "/resume/ack", json=ack).status_code == 204
        assert store.get(thread_id=thread, user_id=7) is None


@pytest.mark.mysql_hitl
def test_mysql_reopen_recovers_pending_checkpoint_and_completed_result(hitl):
    from app.infrastructure.checkpoint_pool import create_pooled_checkpointer
    from app.infrastructure.thread_ownership_repository import ThreadOwnershipRepository
    from app.memory.pending_interrupt_repository import PendingInterruptRepository
    from app.memory.safe_checkpoint_repository import SafeCheckpointRepository
    from tests.shared.hitl_mysql import clean_test_thread, initialize_test_schema, open_test_engine

    password = os.getenv("HITL_TEST_MYSQL_PASSWORD")
    if not password:
        pytest.skip("独立 MySQL 审批测试库凭据未配置")
    _, _, _, context, models, calls, _ = hitl
    thread = str(uuid4())

    engine = open_test_engine()
    saver = None
    try:
        saver = initialize_test_schema(engine)
        store = PendingInterruptRepository(engine)
        registry = SafeCheckpointRegistry(repository=SafeCheckpointRepository(engine))
        assert ThreadOwnershipRepository(engine).create(thread, 7)
        models.append(proposal())
        initial_agent = create_health_agent(saver, enable_memory_hitl=True)
        with pytest.MonkeyPatch.context() as fault:
            fault.setattr(store, "save_waiting", Mock(side_effect=PendingInterruptStorageError("simulated restart")))
            with pytest.raises(PendingInterruptStorageError):
                runtime.run_health_chat(
                    TEXT, initial_agent, thread_id=thread, registry=registry,
                    environment_context=context.make_environment_context(), pending_repository=store, user_id=7,
                )
        head = initial_agent.get_state({"configurable": {"thread_id": thread}})
        original = head.tasks[0].interrupts[0].value["approvalRequest"]["proposalId"]
        assert store.get(thread_id=thread, user_id=7) is None
        engine.dispose()
        engine = open_test_engine()
        registry = SafeCheckpointRegistry(repository=SafeCheckpointRepository(engine))
        store = PendingInterruptRepository(engine)
        saver = create_pooled_checkpointer(engine)
        resumed = saver, registry, store, context, models, calls, None
        waiting = runtime.run_health_chat(
            TEXT, create_health_agent(saver, enable_memory_hitl=True), thread_id=thread, registry=registry,
            environment_context=context.make_environment_context(), pending_repository=store, user_id=7,
        )
        assert waiting.status == "WAITING_APPROVAL"
        assert waiting.approval_request.proposal_id == original
        assert len(calls) == 1
        request = make_request(thread, original, "APPROVED")
        models.append(AIMessage(content="重启后确认。"))
        assert resume(resumed, request).response.data == "重启后确认。"
        assert resume(resumed, request).response.data == "重启后确认。"
        assert len(calls) == 2
        ack = AgentResumeAckRequest(thread_id=thread, proposal_id=request.proposal_id,
                                    decision_id=request.decision_id, decision_version=request.decision_version)
        runtime.acknowledge_memory_approval(ack, user_id=7, pending_repository=store)
        assert store.get(thread_id=thread, user_id=7) is None
        assert registry.get(thread) is not None
    finally:
        if saver is not None:
            clean_test_thread(engine, saver, thread)
        engine.dispose()
