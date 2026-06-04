from contextlib import asynccontextmanager

from fastapi import FastAPI

from auth.router import router as auth_router
from chat.router import router as chat_router
from core.config import get_settings
from graph.server import close_graph_resources, get_compiled_graph

# 应用启动时先加载配置，后续路由、数据库、日志都会复用这份 settings。
settings = get_settings()


@asynccontextmanager
async def lifespan(_: FastAPI):
    print("app startup: begin compiled graph initialization")
    await get_compiled_graph(settings)
    print("app startup: compiled graph initialization completed")
    try:
        yield
    finally:
        print("app shutdown: closing graph resources")
        await close_graph_resources()
        print("app shutdown: graph resources closed")

app = FastAPI(
    title=settings.app.name,
    debug=settings.app.debug,
    lifespan=lifespan,
)

app.include_router(auth_router)
app.include_router(chat_router)
