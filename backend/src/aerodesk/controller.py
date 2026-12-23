"""Platform-independent orchestration. No models, network or background execution."""
from collections.abc import Callable
from pathlib import Path
from threading import Event, Lock
from typing import Protocol

from .models import (
    Action, ClickAction, ScrollAction, KeyAction, LaunchAction, Result, TypeAction,
    UIControl, WindowInfo, WindowRef,
)


class DesktopError(RuntimeError):
    pass


class Cancelled(DesktopError):
    pass


def check_cancelled(stop: Event) -> None:
    if stop.is_set():
        raise Cancelled("Session stopped; start a new session to continue.")


class DesktopDriver(Protocol):
    def windows(self) -> list[WindowInfo]: ...
    def describe(self, target: WindowRef) -> WindowInfo: ...
    def controls(self, target: WindowRef) -> list[UIControl]: ...
    def capture(self, target: WindowRef) -> bytes: ...
    def launch(self, app: str, stop: Event) -> None: ...
    def activate(self, target: WindowRef, stop: Event) -> None: ...
    def click(self, target: WindowRef, x: int, y: int, stop: Event) -> None: ...
    def scroll(self, target: WindowRef, x: int, y: int, delta: int, stop: Event) -> None: ...
    def type_text(self, target: WindowRef, text: str, stop: Event) -> None: ...
    def press(self, target: WindowRef, key: str, stop: Event) -> None: ...


class DesktopSession:
    """One owner, one command at a time. Cancellation is sticky and cooperative."""

    def __init__(self, driver: DesktopDriver):
        self.driver = driver
        self._stop = Event()
        self._lock = Lock()

    def cancel(self) -> None:
        self._stop.set()

    def _validate(self, action: Action) -> str:
        check_cancelled(self._stop)
        if isinstance(action, LaunchAction):
            return f"Launch {action.app}"
        info = self.driver.describe(action.target)
        label = f"{info.title!r} (HWND {info.ref.hwnd}, PID {info.ref.pid})"
        if isinstance(action, (ClickAction, ScrollAction)):
            if not info.bounds.contains(action.x, action.y):
                raise DesktopError("Pointer target is outside the selected window.")
            if isinstance(action, ScrollAction):
                return f"Scroll {action.delta} wheel units at ({action.x}, {action.y}) in {label}"
            return f"Click ({action.x}, {action.y}) in {label}"
        if isinstance(action, TypeAction):
            return f"Type {len(action.text)} printable character(s) in {label}"
        if isinstance(action, KeyAction):
            return f"Press {action.key} in {label}"
        raise DesktopError("Unknown action.")

    def run(
        self, action: Action, *, execute: bool = False,
        approve: Callable[[str], bool] | None = None,
    ) -> Result:
        if not self._lock.acquire(blocking=False):
            raise DesktopError("Another command is in progress.")
        try:
            summary = self._validate(action)
            before = None if isinstance(action, LaunchAction) else self.driver.describe(action.target)
            if not execute:
                return Result(status="preview", summary=summary)
            if approve is None or not approve(summary):
                return Result(status="cancelled", summary="Approval not granted.")
            check_cancelled(self._stop)
            # Revalidate after approval; a window may have closed or moved.
            if self._validate(action) != summary:
                raise DesktopError("Target changed after approval; preview again.")
            if before is not None and self.driver.describe(action.target) != before:
                raise DesktopError("Window geometry changed after approval; preview again.")
            if isinstance(action, LaunchAction):
                self.driver.launch(action.app, self._stop)
            else:
                self.driver.activate(action.target, self._stop)
                check_cancelled(self._stop)
                if isinstance(action, (ClickAction, ScrollAction)) and self.driver.describe(action.target) != before:
                    raise DesktopError("Window geometry changed during activation; preview again.")
                if isinstance(action, ClickAction):
                    self.driver.click(action.target, action.x, action.y, self._stop)
                elif isinstance(action, ScrollAction):
                    self.driver.scroll(action.target, action.x, action.y, action.delta, self._stop)
                elif isinstance(action, TypeAction):
                    self.driver.type_text(action.target, action.text, self._stop)
                elif isinstance(action, KeyAction):
                    self.driver.press(action.target, action.key, self._stop)
            return Result(status="executed", summary=summary)
        finally:
            self._lock.release()

    def save_capture(self, target: WindowRef, path: Path) -> Path:
        """Explicit local capture. The destination must not already exist."""
        if not self._lock.acquire(blocking=False):
            raise DesktopError("Another command is in progress.")
        try:
            check_cancelled(self._stop)
            if path.suffix.lower() != ".png":
                raise DesktopError("Capture destination must have a .png extension.")
            if path.exists():
                raise DesktopError("Capture destination already exists.")
            self.driver.describe(target)
            self.driver.activate(target, self._stop)
            data = self.driver.capture(target)
            check_cancelled(self._stop)
            with path.open("xb") as output:
                output.write(data)
            return path
        finally:
            self._lock.release()
