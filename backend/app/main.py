import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.errors import install_error_handling
from app.api.router import api_router
from app.core.config import get_settings
from app.db.init_db import init_db
from app.db.session import engine
from app.llm import get_llm_provider


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    init_db(engine)
    warm = None
    if get_settings().llm_provider == "ollama":
        # 첫 학생 요청이 모델 올리는 시간(약 5.6초)을 기다리지 않게 미리 올린다. 서버 시작은 막지 않는다
        warm = asyncio.create_task(get_llm_provider().warm_up())
    yield
    if warm is not None and not warm.done():
        warm.cancel()


def build_app() -> FastAPI:
    app = FastAPI(title="ThinkGuard API", version="0.1.0", lifespan=lifespan)
    # 에러 처리를 먼저 등록해 CORS가 그 바깥에 오게 한다 → 401·500 등 에러 응답에도 CORS 헤더가 붙는다
    install_error_handling(app)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=get_settings().cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(api_router)
    return app


app = build_app()
