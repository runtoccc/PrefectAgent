from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from collections.abc import AsyncGenerator

from neo4j import AsyncDriver, AsyncGraphDatabase, AsyncSession

from core.config import Settings, get_settings

_driver: AsyncDriver | None = None
_driver_init_lock = asyncio.Lock()


async def get_neo4j_driver(settings: Settings | None = None) -> AsyncDriver:
    """Lazily create and reuse a single async Neo4j driver."""

    global _driver

    if _driver is not None:
        return _driver

    async with _driver_init_lock:
        if _driver is None:
            resolved_settings = settings or get_settings()
            connect_timeout_seconds = 5.0
            driver = AsyncGraphDatabase.driver(
                resolved_settings.neo4j.uri,
                auth=(
                    resolved_settings.neo4j.username,
                    resolved_settings.neo4j.password,
                ),
                max_connection_pool_size=50,
                connection_timeout=connect_timeout_seconds,
            )

            try:
                # 首次初始化时主动探测连接，并限制等待时间，避免数据库不可达时长时间卡住。
                await asyncio.wait_for(
                    driver.verify_connectivity(),
                    timeout=connect_timeout_seconds,
                )
            except asyncio.TimeoutError as exc:
                await driver.close()
                raise TimeoutError(
                    "Neo4j 连接超时，请检查数据库是否启动，以及 "
                    f"{resolved_settings.neo4j.uri} 是否可达。"
                ) from exc
            except Exception:
                await driver.close()
                raise

            _driver = driver

        assert _driver is not None
        return _driver


@asynccontextmanager
async def get_neo4j_session(
    settings: Settings | None = None,
) -> AsyncGenerator[AsyncSession, None]:
    """Yield one async Neo4j session per use and close it automatically."""

    resolved_settings = settings or get_settings()
    driver = await get_neo4j_driver(settings=resolved_settings)

    async with driver.session(database=resolved_settings.neo4j.database) as session:
        yield session


async def close_neo4j_driver() -> None:
    """Dispose the shared Neo4j driver and its internal connection pool."""

    global _driver

    if _driver is not None:
        await _driver.close()

    _driver = None
