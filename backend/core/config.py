from functools import lru_cache

from pydantic import BaseModel, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class AppSettings(BaseModel):
    name: str = "PerfectAgent Backend"
    env: str = "development"
    debug: bool = True


class PostgresSettings(BaseModel):
    async_url: str = "postgresql+asyncpg://postgres:postgres@127.0.0.1:5432/perfect_agent"
    sync_url: str = "postgresql://postgres:postgres@127.0.0.1:5432/perfect_agent"
    echo: bool = False


class VectorStoreSettings(BaseModel):
    provider: str = "pgvector"
    url: str = ""
    collection: str = "agent_memory"
    embedding_dimension: int = 1536


class AuthSettings(BaseModel):
    jwt_secret: str = "change-me-in-env"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 60
    refresh_token_expire_days: int = 30
    jwt_issuer: str = "perfect-agent-backend"


class MailSettings(BaseModel):
    host: str = ""
    port: int = 80
    username: str = ""
    password: str = ""
    from_address: str = ""
    from_name: str = "PerfectAgent"
    reply_to: str = ""
    use_ssl: bool = False
    timeout_seconds: float = 10.0
    send_cooldown_seconds: int = 120
    verification_code_expire_seconds: int = 300


class ModelSettings(BaseModel):
    base_url: str = ""
    api_key: str = ""
    model: str = ""
    temperature: float = 0.2
    intent_parse_temperature: float = 0.0
    thinking: str = "enabled"
    reasoning_effort: str = "high"
    stream: bool = True
    max_tokens: int | None = None
    timeout_seconds: float = 60.0


class Neo4jSettings(BaseModel):
    uri: str = "bolt://127.0.0.1:7687"
    username: str = "neo4j"
    password: str = ""
    database: str = "neo4j"


class Settings(BaseSettings):
    # 统一使用分组配置，便于继续扩展 Redis、JWT、模型、邮件等设置。
    app: AppSettings = Field(default_factory=AppSettings)
    auth: AuthSettings = Field(default_factory=AuthSettings)
    mail: MailSettings = Field(default_factory=MailSettings)
    compress_every_rounds: int = 4
    hot_window_rounds: int = 2
    kg_compress_every_rounds: int = 2
    kg_hot_window_rounds: int = 3
    kg_evidence_max_rows: int = 50
    kg_evidence_texts_per_group: int = 4
    neo4j: Neo4jSettings = Field(default_factory=Neo4jSettings)
    postgres: PostgresSettings = Field(default_factory=PostgresSettings)
    model: ModelSettings = Field(default_factory=ModelSettings)
    vector_store: VectorStoreSettings = Field(default_factory=VectorStoreSettings)

    # 当前统一从项目根目录下的 .env 读取配置。
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
        env_nested_delimiter="__",
    )


@lru_cache
def get_settings() -> Settings:
    # 配置对象做单例缓存，避免在一次进程生命周期内反复重复解析 .env。
    return Settings()
