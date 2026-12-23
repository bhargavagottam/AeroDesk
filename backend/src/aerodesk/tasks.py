"""Single-session coordinator with revision-bound approval and bounded steps."""
from dataclasses import dataclass, field
from threading import Event, Lock, RLock
from time import monotonic
from uuid import uuid4
from .agent_models import TaskRequest
from .controller import DesktopError, DesktopSession, Cancelled, check_cancelled
from .graph import StepGraph, local_decision
from .models import LaunchAction
from .telemetry import record_step

TERMINAL = {"completed", "stopped", "error"}
MAX_STEPS = 8
MAX_SECONDS = 300


@dataclass
class Task:
    request: TaskRequest
    session: DesktopSession
    id: str = field(default_factory=lambda: str(uuid4()))
    created: float = field(default_factory=monotonic)
    stop: Event = field(default_factory=Event)
    busy: Lock = field(default_factory=Lock)
    lock: RLock = field(default_factory=RLock)
    status: str = "planning"
    message: str = "Preparing task"
    step: int = 0
    revision: int = 0
    history: list[str] = field(default_factory=list)
    action: object = None
    marker: dict | None = None
    observed_window: object = None

    def snapshot(self, engine):
        with self.lock:
            action = self.action.model_dump() if self.action is not None and self.status == "approval" else None
            return {"id": self.id, "status": self.status, "message": self.message,
                    "step": self.step, "revision": self.revision, "action": action,
                    "marker": self.marker if self.status == "completed" else None,
                    "history": list(self.history), "engine": engine,
                    "mode": self.request.mode}

    def bounded(self):
        check_cancelled(self.stop)
        if monotonic() - self.created > MAX_SECONDS:
            raise DesktopError("Task expired; start a new session.")


class TaskManager:
    def __init__(self, driver, planner):
        self.driver = driver
        self.graph = StepGraph(driver, planner)
        self.lock = Lock()
        self.current: Task | None = None

    def snapshot(self):
        with self.lock:
            task = self.current
        return task.snapshot(self.graph.engine) if task else None

    def start(self, request):
        with self.lock:
            if self.current and (self.current.busy.locked() or self.current.status not in TERMINAL):
                raise DesktopError("Stop or complete the current task first.")
            task = Task(request, DesktopSession(self.driver))
            task.busy.acquire()
            self.current = task
        try:
            return self._plan(task)
        finally:
            task.busy.release()

    def _get(self, task_id):
        with self.lock:
            task = self.current
            if task is None or task.id != task_id:
                raise DesktopError("Task is stale or no longer active.")
            if not task.busy.acquire(blocking=False):
                raise DesktopError("Task is busy.")
            return task

    def _error(self, task, exc):
        with task.lock:
            if task.stop.is_set() or isinstance(exc, Cancelled):
                task.status, task.message = "stopped", "Stopped. Previously executed input cannot be undone."
            else:
                task.status, task.message = "error", str(exc) if isinstance(exc, DesktopError) else "Task failed validation or execution."
            task.action = None
            task.revision += 1
        return task.snapshot(self.graph.engine)

    def _plan(self, task):
        start = monotonic()
        kind = "unknown"
        try:
            task.bounded()
            with task.lock:
                if task.step >= MAX_STEPS:
                    raise DesktopError("Step limit reached; review manually.")
                task.status, task.message = "planning", "Observing and planning one step."
                task.action = None
                task.revision += 1
            result = self.graph.run(task.request, task.history, task.stop, local_done=task.step > 0)
            decision, action, marker = result["decision"], result["action"], result["marker"]
            kind = decision.kind
            with task.lock:
                task.bounded()
                task.message = decision.message
                task.marker = marker
                task.action = action
                task.observed_window = self.driver.describe(task.request.target) if task.request.target else None
                if task.observed_window and (task.observed_window.bounds != result["observation"].bounds or task.observed_window.title != result["observation"].title):
                    raise DesktopError("Window moved since observation; restart task.")
                if action is not None:
                    task.status = "approval"
                else:
                    task.status = "completed"
                task.revision += 1
            return task.snapshot(self.graph.engine)
        except Exception as exc:
            return self._error(task, exc)
        finally:
            record_step(engine=self.graph.engine, status=task.status,
                        duration_ms=int((monotonic()-start)*1000), kind=kind)

    def approve(self, task_id, revision):
        task = self._get(task_id)
        try:
            with task.lock:
                if task.status != "approval" or task.revision != revision or task.action is None:
                    raise DesktopError("Approval is stale or missing.")
                action = task.action
                task.status = "executing"
                task.revision += 1
            try:
                task.bounded()
                if task.observed_window and self.driver.describe(task.request.target) != task.observed_window:
                    raise DesktopError("Window changed since proposal; restart task.")
                # Controller validates exact action, target identity and focus again.
                result = task.session.run(action, execute=True, approve=lambda _: not task.stop.is_set())
                task.bounded()
                if result.status != "executed":
                    raise Cancelled("Action not executed.")
                # Basic verification is deliberately not a claim that the user goal succeeded.
                if task.request.target and not isinstance(action, LaunchAction):
                    self.driver.describe(task.request.target)
                with task.lock:
                    task.bounded()
                    task.step += 1
                    task.history.append(f"Step {task.step}: {action.kind} input dispatched; outcome not yet verified.")
                    task.action = None
                    if local_decision(task.request) is not None:
                        task.status, task.message = "completed", "Local input dispatched. Check the target window to verify the outcome."
                    else:
                        task.status, task.message = "next", "Input dispatched. Continue to observe the result and plan the next step."
                    task.revision += 1
                return task.snapshot(self.graph.engine)
            except Exception as exc:
                return self._error(task, exc)
        finally:
            task.busy.release()

    def advance(self, task_id, revision):
        task = self._get(task_id)
        try:
            with task.lock:
                if task.status != "next" or task.revision != revision:
                    raise DesktopError("Continue request is stale.")
            return self._plan(task)
        finally:
            task.busy.release()

    def stop(self, task_id=None):
        with self.lock:
            task = self.current
            if not task or (task_id is not None and task.id != task_id):
                return None if not task else task.snapshot(self.graph.engine)
            task.stop.set()
            task.session.cancel()
        with task.lock:
            task.status, task.message = "stopped", "Stopped. Previously executed input cannot be undone."
            task.action = None
            task.marker = None
            task.revision += 1
        return task.snapshot(self.graph.engine)
