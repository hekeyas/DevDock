import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.api.desktop import login, router as desktop
from app.db.session import Session
from app.services import local_release, native_codex
from app.services.editor import editor
from app.services.github import DesktopError


@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        yield
    finally:
        await asyncio.to_thread(local_release.close_all)
        await asyncio.to_thread(native_codex.close_all)
        await asyncio.to_thread(editor.close)
        await login.cancel()


app = FastAPI(title="DevDock API", version="0.1.0", lifespan=lifespan)


@app.exception_handler(RequestValidationError)
async def invalid_input(request: Request, exc: RequestValidationError):
    if "/deployment/" in request.url.path:
        return JSONResponse({"detail": "请检查部署参数并重新确认。"}, status_code=422)
    if request.url.path.startswith("/api/v1/desktop/settings/agents"):
        # FastAPI's default validation response includes the submitted input.
        return JSONResponse(
            {"detail": "请检查模型名称、服务地址和 Agent 配置字段。"}, status_code=422
        )
    return await request_validation_exception_handler(request, exc)


@app.exception_handler(DesktopError)
async def desktop_error(request: Request, exc: DesktopError):
    return JSONResponse(
        {"detail": str(exc)},
        status_code=exc.status,
        headers={"Cache-Control": "no-store"},
    )


@app.get("/api/v1/health")
def health():
    with Session() as db:
        db.execute(text("SELECT 1"))
    return {"status": "ready"}


app.include_router(desktop)
