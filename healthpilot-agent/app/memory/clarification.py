"""已审查的待澄清问答；与 Agent Checkpoint 分开保存。"""
from dataclasses import dataclass
from threading import RLock
from typing import Literal

from app.memory.checkpointer import build_thread_config


@dataclass(frozen=True)
class PendingClarification:
    messages: tuple[tuple[Literal["user", "assistant"], str], ...]
    checkpoint_id: str | None
    checkpoint_ns: str = ""


class ClarificationStore:
    """进程内独立问答记录，由所属注册表隔离，整轮操作仍持有会话锁。"""

    def __init__(self):
        self._pending: dict[str, PendingClarification] = {}
        self._lock = RLock()

    @staticmethod
    def _key(thread_id: str) -> str:
        return build_thread_config(thread_id)["configurable"]["thread_id"]

    def get(self, thread_id: str) -> PendingClarification | None:
        key = self._key(thread_id)
        with self._lock:
            return self._pending.get(key)

    def save(self, thread_id: str, pending: PendingClarification) -> None:
        key = self._key(thread_id)
        with self._lock:
            self._pending[key] = pending

    def remove(self, thread_id: str) -> None:
        key = self._key(thread_id)
        with self._lock:
            self._pending.pop(key, None)
