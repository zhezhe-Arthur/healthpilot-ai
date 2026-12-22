from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

import os

from dotenv import load_dotenv

load_dotenv()

class Settings(BaseSettings):
    # 运行环境
    app_env: str = "development"

    # DeepSeek 模型配置
    deepseek_api_key: str = ""
    deepseek_model: str = "deepseek-flash"


     # Java业务服务配置

    java_server_url: str = Field(
        default="http://127.0.0.1:8080",
        min_length=1,
    )

    # HTTP连接池
    java_http_max_connections: int = Field(
        default=20,
        ge=1,
        le=500,
    )

    java_http_max_keepalive_connections: int = Field(
        default=10,
        ge=0,
        le=500,
    )

    java_http_keepalive_expiry: float = Field(
        default=30.0,
        gt=0,
        le=300,
    )

    # HTTP超时
    java_http_connect_timeout: float = Field(
        default=3.0,
        gt=0,
        le=60,
    )

    java_http_read_timeout: float = Field(
        default=10.0,
        gt=0,
        le=120,
    )

    java_http_write_timeout: float = Field(
        default=3.0,
        gt=0,
        le=60,
    )

    java_http_pool_timeout: float = Field(
        default=2.0,
        gt=0,
        le=60,
    )

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )
    # FastAPI 同步线程池容量
    app_thread_pool_tokens: int = Field(
        default=40,
        ge=1,
        le=500,
        description="FastAPI 同步工作线程池容量",
    )

    # 模型并发保护

    local_model_max_concurrency: int = Field(
        default=1,
        ge=1,
        le=100,
    )

    local_model_queue_timeout: float = Field(
        default=10.0,
        gt=0,
        le=120,
    )

    deepseek_max_concurrency: int = Field(
        default=10,
        ge=1,
        le=500,
    )

    deepseek_queue_timeout: float = Field(
        default=10.0,
        gt=0,
        le=120,
    )

    # Redis 基础设施配置
    redis_url: str = "redis://127.0.0.1:6379/0"

    redis_max_connections: int = Field(
        default=20,
        ge=1,
        le=500,
    )

    redis_pool_timeout: float = Field(
        default=2.0,
        gt=0,
        le=60,
    )

    redis_connect_timeout: float = Field(
        default=3.0,
        gt=0,
        le=60,
    )

    redis_socket_timeout: float = Field(
        default=3.0,
        gt=0,
        le=60,
    )

    redis_health_check_interval: int = Field(
        default=30,
        ge=0,
        le=3600,
    )

    # 缓存配置
    cache_key_prefix: str = Field(
        default="healthpilot:v1",
        min_length=1,
        max_length=100,
    )

    cache_default_ttl: int = Field(
        default=300,
        ge=1,
        le=86400,
    )
    # 限制等待其他线程结果的时间
    cache_singleflight_timeout: float = Field(
        default=5.0,
        gt=0,
        le=120,
    )

    # 空值缓存
    cache_negative_ttl: int = Field(
        default=30,
        ge=1,
        le=300,
    )

    cache_ttl_jitter: int = Field(
        default=60,
        ge=0,
        le=3600,
    )

    # Redis 请求限流配置
    # 是否启用限流
    rate_limit_enabled: bool = True

    # 单用户最大请求数量
    rate_limit_chat_max_requests: int = Field(
        default=10,
        ge=1,
        le=10000,
    )

    # 单用户滑动窗口时间（秒）
    rate_limit_chat_window_seconds: int = Field(
        default=60,
        ge=1,
        le=86400,
    )

    # 全局最大请求数量（新增）
    rate_limit_global_max_requests: int = Field(
        default=60,
        ge=1,
        le=100000,
    )

    # 全局滑动窗口时间（秒）（新增）
    rate_limit_global_window_seconds: int = Field(
        default=60,
        ge=1,
        le=86400,
    )

    # Java Service JWT 认证配置
    # RSA 公钥文件位置
    service_jwt_public_key_path: str = Field(
        default="D:/AI/healthpilot-secrets/java-service-public.pem",
        min_length=1,
    )

    # JWT 签发方
    service_jwt_issuer: str = Field(
        default="healthpilot-java",
        min_length=1,
    )

    # JWT 接收方
    service_jwt_audience: str = Field(
        default="healthpilot-agent",
        min_length=1,
    )

    # JWT 最大有效期
    service_jwt_max_ttl: int = Field(
        default=30,
        ge=1,
        le=60,
    )

    # 允许的服务器时间偏差
    service_jwt_leeway: int = Field(
        default=3,
        ge=0,
        le=10,
    )

    # 与 Java delegation-jwt.audience 一致
    delegation_jwt_audience: str = Field(default="healthpilot-java-delegation", min_length=1)

    # Python -> Java 出站服务 JWT 配置
    # RSA 私钥文件路径
    outbound_service_jwt_private_key_path: str = Field(
        default="D:/AI/healthpilot-secrets/python-service-private.pem",
        min_length=1,
    )
    # JWT 签发方
    outbound_service_jwt_issuer: str = Field(
        default="healthpilot-agent",
        min_length=1,
    )
    # JWT 接收方
    outbound_service_jwt_audience: str = Field(
        default="healthpilot-java-internal",
        min_length=1,
    )
    # JWT 有效期
    outbound_service_jwt_expiration_seconds: int = Field(
        default=30,
        ge=1,
        le=60,
    )

    # LangGraph Checkpointer MySQL 配置
    # 数据库服务器地址
    checkpoint_mysql_host: str = Field(
        default="127.0.0.1",
        min_length=1,
        max_length=255,
    )

    # 数据库端口
    checkpoint_mysql_port: int = Field(
        default=3306,
        ge=1,
        le=65535,
    )

    # Agent 状态数据库名称
    checkpoint_mysql_database: str = Field(
        default="healthpilot_agent",
        min_length=1,
        max_length=64,
    )

    # 数据库用户名
    checkpoint_mysql_user: str = Field(
        default="healthpilot_agent",
        min_length=1,
        max_length=32,
    )

    # 数据库密码
    checkpoint_mysql_password: SecretStr = Field(
        default=SecretStr(""),
    )

    # 建立数据库连接的超时时间
    checkpoint_mysql_connect_timeout: int = Field(
        default=5,
        ge=1,
        le=60,
    )

    # 数据库读取超时时间
    checkpoint_mysql_read_timeout: int = Field(
        default=10,
        ge=1,
        le=120,
    )

    # 数据库写入超时时间
    checkpoint_mysql_write_timeout: int = Field(
        default=10,
        ge=1,
        le=120,
    )

    # Checkpointer MySQL 连接池配置
    # 连接池常驻连接容量
    checkpoint_mysql_pool_size: int = Field(
        default=5,
        ge=1,
        le=50,
    )

    # 允许额外创建的临时连接数
    checkpoint_mysql_max_overflow: int = Field(
        default=5,
        ge=0,
        le=50,
    )

    # 等待获取数据库连接的超时时间
    checkpoint_mysql_pool_timeout: int = Field(
        default=5,
        ge=1,
        le=60,
    )

    # 数据库连接回收时间
    checkpoint_mysql_pool_recycle: int = Field(
        default=1800,
        ge=60,
        le=86400,
    )

    # 环境感知工具配置

    # 是否启用和风天气
    qweather_enabled: bool = False

    # 和风天气专属 API Host
    qweather_api_host: str = ""

    # 开发者 ID
    qweather_developer_id: str = ""

    # 项目 ID
    qweather_project_id: str = ""

    # JWT 凭据 ID
    qweather_credential_id: str = ""

    # Ed25519 私钥路径
    qweather_private_key_path: str = (
        "D:/AI/healthpilot-secrets/"
        "qweather-private.pem"
    )

    # JWT 有效期（秒）
    qweather_jwt_ttl: int = Field(
        default=900,
        ge=60,
        le=3600,
    )

    # Tavily 互联网搜索配置

    # 是否启用互联网搜索
    tavily_enabled: bool = False

    # Tavily API Key
    tavily_api_key: SecretStr = Field(
        default=SecretStr(""),
    )

    # 默认最大搜索结果数量
    tavily_max_results: int = Field(
        default=5,
        ge=1,
        le=10,
    )

    # 环境感知 HTTP 配置
    environment_http_connect_timeout: float = Field(
        default=3.0,
        gt=0,
        le=30,
    )

    environment_http_read_timeout: float = Field(
        default=10.0,
        gt=0,
        le=60,
    )

    environment_http_max_connections: int = Field(
        default=10,
        ge=1,
        le=100,
    )

    # 环境感知缓存配置
    environment_cache_enabled: bool = True

    # 实时天气：5分钟
    environment_current_weather_ttl: int = Field(
        default=300,
        ge=1,
        le=1800,
    )

    # 七天天气预报：30分钟
    environment_weather_forecast_ttl: int = Field(
        default=1800,
        ge=1,
        le=21600,
    )

    # 实时空气质量：15分钟
    environment_air_quality_ttl: int = Field(
        default=900,
        ge=1,
        le=3600,
    )

    # 空气质量预报：1小时
    environment_air_quality_forecast_ttl: int = Field(
        default=3600,
        ge=1,
        le=43200,
    )

    # 日照信息：6小时
    environment_sunlight_ttl: int = Field(
        default=21600,
        ge=1,
        le=86400,
    )

    # 气象灾害预警：2分钟
    environment_weather_alert_ttl: int = Field(
        default=120,
        ge=1,
        le=180,
    )

    # 互联网搜索：10分钟
    environment_web_search_ttl: int = Field(
        default=600,
        ge=1,
        le=3600,
    )


settings = Settings()

# Qwen3Guard 安全模型配置
GUARD_BASE_URL = os.getenv(
    "GUARD_BASE_URL",
    "http://127.0.0.1:11434",
).rstrip("/")


GUARD_MODEL = os.getenv(
    "GUARD_MODEL",
    "hf.co/ShahzebKhoso/Qwen3Guard-Gen-8B-GGUF:Q4_K_M",
)


GUARD_API_KEY = os.getenv(
    "GUARD_API_KEY",
    "",
)


GUARD_TIMEOUT = float(
    os.getenv("GUARD_TIMEOUT", "30")
)


GUARD_MAX_ATTEMPTS = int(
    os.getenv("GUARD_MAX_ATTEMPTS", "3")
)


GUARD_RETRY_DELAY = float(
    os.getenv("GUARD_RETRY_DELAY", "0.5")
)

if not GUARD_BASE_URL:
    raise ValueError("GUARD_BASE_URL 不能为空")

if not GUARD_MODEL.strip():
    raise ValueError("GUARD_MODEL 不能为空")

if GUARD_TIMEOUT <= 0:
    raise ValueError("GUARD_TIMEOUT 必须大于 0")

if GUARD_MAX_ATTEMPTS < 1:
    raise ValueError("GUARD_MAX_ATTEMPTS 必须大于等于 1")

if GUARD_RETRY_DELAY < 0:
    raise ValueError("GUARD_RETRY_DELAY 不能小于 0")

# 小型 LLM 意图识别配置
# 推理服务地址，移除末尾的斜杠
INTENT_BASE_URL = os.getenv(
    "INTENT_BASE_URL",
    "http://127.0.0.1:11434",
).rstrip("/")

# 意图识别模型名称
INTENT_MODEL = os.getenv(
    "INTENT_MODEL",
    "qwen3:1.7b",
)

# 远程服务认证密钥
INTENT_API_KEY = os.getenv(
    "INTENT_API_KEY",
    "",
)

# 单次请求超时时间
INTENT_TIMEOUT = float(
    os.getenv("INTENT_TIMEOUT", "60")
)

# 最大尝试次数
INTENT_MAX_ATTEMPTS = int(
    os.getenv("INTENT_MAX_ATTEMPTS", "2")
)

# 重试等待时间
INTENT_RETRY_DELAY = float(
    os.getenv("INTENT_RETRY_DELAY", "0.5")
)


# 意图识别配置校验

if not INTENT_BASE_URL.startswith(
    ("http://", "https://")
):
    raise ValueError("INTENT_BASE_URL 格式不正确")

if not INTENT_MODEL.strip():
    raise ValueError("INTENT_MODEL 不能为空")

if INTENT_TIMEOUT <= 0:
    raise ValueError("INTENT_TIMEOUT 必须大于 0")

if INTENT_MAX_ATTEMPTS < 1:
    raise ValueError("INTENT_MAX_ATTEMPTS 必须大于等于 1")

if INTENT_RETRY_DELAY < 0:
    raise ValueError("INTENT_RETRY_DELAY 不能小于 0")
