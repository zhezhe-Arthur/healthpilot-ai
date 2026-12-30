"""Isolated FastAPI process for the Java–Python approval acceptance test."""

from contextlib import asynccontextmanager
from pathlib import Path
from socket import create_server
from threading import Lock, Thread
from unittest.mock import patch
import sys

import uvicorn
from fastapi import FastAPI
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_openai import ChatOpenAI

from app.agent.health_agent import create_health_agent
from app.api import dependencies
from app.api.chat import router
from app.api.exception_handlers import register_exception_handlers
from app.guardrails.llm_guard import GuardResult
from app.infrastructure import replay_protection
from app.infrastructure.replay_protection import ReplayAttackError
from app.infrastructure.thread_ownership_repository import ThreadOwnershipRepository
from app.memory.pending_interrupt_repository import PendingInterruptRepository, PendingInterruptStorageError
from app.memory.safe_checkpoint import SafeCheckpointRegistry
from app.memory.safe_checkpoint_repository import SafeCheckpointRepository
from app.middleware import safety_middleware
from tests.shared.hitl_mysql import clean_test_thread, initialize_test_schema, open_test_engine


class FirstWriteFailure(PendingInterruptRepository):
    def __init__(self, engine):
        super().__init__(engine)
        self.failed = False

    def save_waiting(self, *, record, user_id):
        if not self.failed:
            self.failed = True
            raise PendingInterruptStorageError("injected failure before pending row")
        return super().save_waiting(record=record, user_id=user_id)


def serve(ready_file):
    threads = set()
    consumed_jtis = set()
    lock = Lock()

    class Ownership(ThreadOwnershipRepository):
        def create(self, thread_id, user_id):
            created = super().create(thread_id, user_id)
            if created:
                threads.add(thread_id)
            return created

    class JavaReadFixture:
        def get_user_memory_by_key(self, _identity, _key):
            return None

    def consume(context):
        with lock:
            if context.jti in consumed_jtis:
                raise ReplayAttackError("fixture replay")
            consumed_jtis.add(context.jti)

    def generate(_model, messages, **_kwargs):
        latest = next((message for message in reversed(messages) if isinstance(message, HumanMessage)), None)
        text = latest.content if latest is not None else ""
        if isinstance(messages[-1], ToolMessage):
            assert messages[-1].name == "propose_memory_change"
            result = AIMessage(content="测试审批已经处理。")
        elif text == "记录我的体重":
            result = AIMessage(content="", tool_calls=[{
                "name": "propose_memory_change", "id": "hitl-http-memory",
                "args": {"category": "PREFERENCE", "memory_key": "testing.preference",
                         "evidence": text, "content": text},
            }])
        else:
            result = AIMessage(content="测试后续回复。")
        return ChatResult(generations=[ChatGeneration(message=result)])

    @asynccontextmanager
    async def lifespan(application):
        engine = open_test_engine()
        saver = None
        try:
            saver = initialize_test_schema(engine)
            state = application.state
            state.thread_ownership_repository = Ownership(engine)
            state.safe_checkpoint_registry = SafeCheckpointRegistry(repository=SafeCheckpointRepository(engine))
            state.pending_interrupt_repository = FirstWriteFailure(engine)
            state.health_agent = create_health_agent(saver, enable_memory_hitl=True)
            state.environment_service = None
            state.java_business_client = JavaReadFixture()
            yield
        finally:
            if saver is not None:
                for thread_id in threads:
                    clean_test_thread(engine, saver, thread_id)
            engine.dispose()

    app = FastAPI(lifespan=lifespan)
    app.include_router(router)
    register_exception_handlers(app)

    @app.get("/health")
    def health():
        return {"ok": True}

    with (
        create_server(("127.0.0.1", 0)) as listener,
        patch.object(ChatOpenAI, "_generate", generate),
        patch.object(replay_protection, "consume_service_jwt", consume),
        patch.object(dependencies, "enforce_chat_rate_limit", lambda _user_id: None),
        patch.object(safety_middleware, "guarded_call",
                     return_value=GuardResult(decision="PASS", safety="Safe", categories=[])),
    ):
        server = uvicorn.Server(uvicorn.Config(app, access_log=False, log_level="warning"))

        def wait_for_stop():
            sys.stdin.buffer.readline()
            server.should_exit = True

        Thread(target=wait_for_stop, daemon=True).start()
        Path(ready_file).write_text(str(listener.getsockname()[1]), encoding="ascii")
        server.run(sockets=[listener])


if __name__ == "__main__":
    serve(sys.argv[1])
