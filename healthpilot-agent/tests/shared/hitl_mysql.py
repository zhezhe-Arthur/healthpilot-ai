"""MySQL fixture restricted to the standalone Agent acceptance schema."""

import os
from pathlib import Path

from sqlalchemy import URL, create_engine, text

from app.infrastructure.checkpoint_pool import create_pooled_checkpointer


DATABASE = "healthpilot_agent_test"


def open_test_engine():
    url = URL.create(
        "mysql+pymysql", username=os.getenv("HITL_TEST_MYSQL_USER", "healthpilot_test_runner"),
        password=os.environ["HITL_TEST_MYSQL_PASSWORD"], host="127.0.0.1",
        port=int(os.getenv("HITL_TEST_MYSQL_PORT", "3306")), database=DATABASE,
        query={"charset": "utf8mb4"},
    )
    return create_engine(url, isolation_level="AUTOCOMMIT", hide_parameters=True, connect_args={"connect_timeout": 4})


def initialize_test_schema(engine):
    migrations = Path(__file__).resolve().parents[2] / "scripts" / "migrations"
    with engine.connect() as connection:
        assert connection.scalar(text("SELECT DATABASE()")) == DATABASE
        for version in ("V001", "V002", "V003", "V005"):
            migration, = migrations.glob(version + "__*.sql")
            connection.exec_driver_sql(
                migration.read_text(encoding="utf-8-sig").replace("healthpilot_agent.", DATABASE + ".")
            )
    saver = create_pooled_checkpointer(engine)
    saver.setup()
    return saver


def clean_test_thread(engine, saver, thread):
    saver.delete_thread(thread)
    with engine.begin() as connection:
        for table in ("agent_pending_interrupts", "agent_pending_clarifications",
                      "agent_safe_checkpoints", "agent_thread_ownership"):
            connection.execute(text(f"DELETE FROM {table} WHERE thread_id = :thread"), {"thread": thread})
