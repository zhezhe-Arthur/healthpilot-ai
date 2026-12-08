"""容量配置在启动时校验；测试只读取无密钥字段。"""
import pytest
from pydantic import ValidationError

from app.config import Settings


@pytest.mark.parametrize("field,value", [
    ("local_model_max_concurrency", 0), ("local_model_max_concurrency", 101),
    ("local_model_max_concurrency", 1.5),
    ("deepseek_max_concurrency", 0), ("deepseek_max_concurrency", 501),
    ("deepseek_max_concurrency", 1.5),
    ("local_model_queue_timeout", 0), ("local_model_queue_timeout", 121),
    ("local_model_queue_timeout", float("nan")), ("local_model_queue_timeout", float("inf")),
    ("deepseek_queue_timeout", 0), ("deepseek_queue_timeout", 121),
    ("deepseek_queue_timeout", float("nan")), ("deepseek_queue_timeout", float("inf")),
])
def test_invalid_model_capacity_rejected(field, value):
    with pytest.raises(ValidationError):
        Settings(_env_file=None, **{field: value})


def test_capacity_environment_names_and_units(monkeypatch):
    values = {
        "APP_THREAD_POOL_TOKENS": "3", "LOCAL_MODEL_MAX_CONCURRENCY": "2",
        "LOCAL_MODEL_QUEUE_TIMEOUT": "0.25", "DEEPSEEK_MAX_CONCURRENCY": "4",
        "DEEPSEEK_QUEUE_TIMEOUT": "0.5",
    }
    for key, value in values.items():
        monkeypatch.setenv(key, value)
    config = Settings(_env_file=None)
    for key, value in values.items():
        assert getattr(config, key.lower()) == float(value)
