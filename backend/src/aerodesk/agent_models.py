"""Agent planning contracts. A model can propose; it cannot execute."""
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator
from .models import WindowRef, Bounds, UIControl


class TaskRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    prompt: str = Field(min_length=1, max_length=2000)
    mode: Literal["guide", "agent"] = "guide"
    target: WindowRef | None = None
    share_screen: bool = False
    share_controls: bool = False

    @model_validator(mode="after")
    def validate_scope(self):
        if (self.share_screen or self.share_controls) and self.target is None:
            raise ValueError("Select a window before sharing screen or controls.")
        if not self.prompt.strip():
            raise ValueError("Enter a task.")
        return self


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    kind: Literal["answer", "finish", "guide", "click", "scroll", "type", "key", "launch"]
    message: str = Field(min_length=1, max_length=1000)
    x: int | None = Field(default=None, ge=0, le=999)
    y: int | None = Field(default=None, ge=0, le=999)
    delta: int | None = Field(default=None, ge=-1200, le=1200)
    text: str | None = Field(default=None, max_length=1000)
    key: Literal["tab", "escape", "left", "right", "up", "down", "home", "end", "enter"] | None = None
    app: Literal["notepad", "calculator"] | None = None

    @model_validator(mode="after")
    def validate_fields(self):
        actual = {k for k in ("x", "y", "delta", "text", "key", "app") if getattr(self, k) is not None}
        expected = {"guide": {"x", "y"}, "click": {"x", "y"}, "scroll": {"x", "y", "delta"}, "type": {"text"},
                    "key": {"key"}, "launch": {"app"}}.get(self.kind, set())
        if actual != expected:
            raise ValueError("Decision fields do not match kind.")
        return self


class Observation(BaseModel):
    title: str = ""
    bounds: Bounds | None = None
    controls: list[UIControl] = Field(default_factory=list)
    image: bytes | None = None  # Never expose in task response or trace.
