"""Authenticated loopback-only API; no automatic actions or public listener."""
import asyncio
import hmac
import os
from threading import Lock
from fastapi import FastAPI, Depends, Header, HTTPException, Request, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, ConfigDict, Field
from .agent_models import TaskRequest
from .controller import DesktopError
from .provider import CompatiblePlanner
from .tasks import TaskManager
from .voice import transcribe


class Revision(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    revision: int = Field(ge=0)


def create_app(driver, planner, token: str):
    if len(token) < 32:
        raise RuntimeError("A strong local session token is required.")
    manager = TaskManager(driver, planner)
    app = FastAPI(title="AeroDesk local API", docs_url=None, redoc_url=None, openapi_url=None)
    voice_lock = Lock()

    def authorize(request: Request, x_aerodesk_token: str = Header(default="")):
        if request.client and request.client.host not in {"127.0.0.1", "::1", "testclient"}:
            raise HTTPException(403, "Loopback only.")
        if request.headers.get("origin"):
            raise HTTPException(403, "Browser origins are not accepted.")
        if not hmac.compare_digest(x_aerodesk_token, token):
            raise HTTPException(401, "Unauthorized.")

    deps = [Depends(authorize)]

    @app.exception_handler(DesktopError)
    async def desktop_error(_, exc):
        from fastapi.responses import JSONResponse
        return JSONResponse(status_code=409, content={"detail": str(exc)})

    @app.get("/health", dependencies=deps)
    def health():
        return {"status": "ready", "engine": manager.graph.engine,
                "model_configured": planner is not None,
                "voice_configured": bool(os.getenv("AERODESK_WHISPER_MODEL"))}

    @app.get("/windows", dependencies=deps)
    def windows():
        return driver.windows()

    @app.post("/tasks", dependencies=deps)
    def start(body: TaskRequest):
        return manager.start(body)

    @app.get("/tasks/current", dependencies=deps)
    def current():
        return manager.snapshot()

    @app.post("/tasks/{task_id}/approve", dependencies=deps)
    def approve(task_id: str, body: Revision):
        return manager.approve(task_id, body.revision)

    @app.post("/tasks/{task_id}/next", dependencies=deps)
    def advance(task_id: str, body: Revision):
        return manager.advance(task_id, body.revision)

    @app.post("/stop", dependencies=deps)
    def stop():
        return manager.stop()

    @app.websocket("/events")
    async def events(ws: WebSocket):
        if ws.client and ws.client.host not in {"127.0.0.1", "::1", "testclient"}:
            await ws.close(code=1008)
            return
        if ws.headers.get("origin"):
            await ws.close(code=1008)
            return
        await ws.accept()
        try:
            secret = await asyncio.wait_for(ws.receive_text(), timeout=5)
            if not hmac.compare_digest(secret, token):
                await ws.close(code=1008)
                return
            last = object()
            while True:
                state = manager.snapshot()
                if state != last:
                    await ws.send_json(state)
                    last = state
                try:
                    incoming = await asyncio.wait_for(ws.receive(), timeout=0.35)
                    if incoming["type"] == "websocket.disconnect":
                        return
                except TimeoutError:
                    continue
        except (WebSocketDisconnect, TimeoutError, RuntimeError, OSError):
            pass

    @app.post("/voice", dependencies=deps)
    async def voice(request: Request):
        from starlette.concurrency import run_in_threadpool
        data = bytearray()
        async for chunk in request.stream():
            data.extend(chunk)
            if len(data) > 8 * 1024 * 1024:
                raise HTTPException(413, "Audio exceeds 8 MB.")
        if not voice_lock.acquire(blocking=False):
            raise HTTPException(409, "Transcription already running.")
        try:
            return {"text": await run_in_threadpool(transcribe, bytes(data))}
        finally:
            voice_lock.release()

    return app


def main():
    # Ensure automatic SDK graph tracing is off even if inherited from developer shell.
    os.environ["LANGSMITH_TRACING"] = "false"
    os.environ["LANGCHAIN_TRACING_V2"] = "false"
    from .windows import WindowsDriver
    import uvicorn
    token = os.environ.get("AERODESK_SERVER_TOKEN", "")
    app = create_app(WindowsDriver(), CompatiblePlanner.from_env(), token)
    port = int(os.getenv("AERODESK_PORT", "8765"))
    uvicorn.run(app, host="127.0.0.1", port=port, access_log=False, log_level="warning")


if __name__ == "__main__":
    main()
