"""Optional LangSmith metrics only. No prompt, window title, screenshots or model response."""
import os
from datetime import datetime, timezone
from uuid import uuid4


def record_step(*, engine: str, status: str, duration_ms: int, kind: str) -> None:
    if os.getenv("AERODESK_LANGSMITH_METRICS") != "1" or not os.getenv("LANGSMITH_API_KEY"):
        return
    try:
        from langsmith import Client
        from threading import Thread
        def send():
            try:
                client = Client()
                now = datetime.now(timezone.utc)
                client.create_run(
                    name="AeroDesk step metrics", run_type="chain",
                    inputs={"engine": engine, "action_kind": kind},
                    outputs={"status": status, "duration_ms": duration_ms},
                    id=uuid4(), start_time=now, end_time=now,
                    project_name=os.getenv("LANGSMITH_PROJECT", "aerodesk-dev"),
                )
            except Exception:
                pass
        Thread(target=send, daemon=True).start()
    except Exception:
        pass
