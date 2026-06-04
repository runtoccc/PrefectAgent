from collections.abc import AsyncIterator

from sqlalchemy.orm import DeclarativeBase
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine

from core.config import Settings, get_settings


class Base(DeclarativeBase):
    """后续所有 ORM 模型统一继承的基类。"""


# 进程内复用数据库引擎和 session factory，避免每次请求重复创建重资源。
_engine: AsyncEngine | None = None
_session_factory: async_sessionmaker[AsyncSession] | None = None


def get_engine(settings: Settings | None = None) -> AsyncEngine:
    global _engine

    if _engine is None:
        resolved_settings = settings or get_settings()
        # 这里使用异步引擎，后续 FastAPI + AsyncSession 主链路都依赖它。
        _engine = create_async_engine(
            resolved_settings.postgres.async_url,
            echo=resolved_settings.postgres.echo,
            pool_pre_ping=True,
            pool_size=10,
            max_overflow=20,
        )

    return _engine


def get_session_factory(
    settings: Settings | None = None,
) -> async_sessionmaker[AsyncSession]:
    global _session_factory

    if _session_factory is None:
        engine = get_engine(settings=settings)
        # 统一生成 AsyncSession，供 Repository / Service 通过 Depends 注入使用。
        _session_factory = async_sessionmaker(
            bind=engine,
            expire_on_commit=False,
            class_=AsyncSession,
        )

    return _session_factory


async def get_db_session() -> AsyncIterator[AsyncSession]:
    # FastAPI 依赖入口：每个请求拿到一个独立 session，用完自动关闭。
    session_factory = get_session_factory()
    async with session_factory() as session:
        yield session


async def dispose_engine() -> None:
    global _engine, _session_factory

    if _engine is not None:
        # 应用关闭时释放连接池资源，避免残留连接。
        await _engine.dispose()

    _engine = None
    _session_factory = None
