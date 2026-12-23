"""Validated, serializable contracts for future agent tools."""
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)


class WindowRef(StrictModel):
    hwnd: int = Field(gt=0)
    pid: int = Field(gt=0)


class Bounds(StrictModel):
    left: int
    top: int
    right: int
    bottom: int

    def contains(self, x: int, y: int) -> bool:
        return self.left <= x < self.right and self.top <= y < self.bottom


class WindowInfo(StrictModel):
    ref: WindowRef
    title: str
    bounds: Bounds


class UIControl(StrictModel):
    name: str
    control_type: str
    bounds: Bounds


class LaunchAction(StrictModel):
    kind: Literal["launch"] = "launch"
    app: Literal["notepad", "calculator"]


class ClickAction(StrictModel):
    kind: Literal["click"] = "click"
    target: WindowRef
    x: int
    y: int


class ScrollAction(StrictModel):
    kind: Literal["scroll"] = "scroll"
    target: WindowRef
    x: int
    y: int
    delta: int = Field(ge=-1200, le=1200)

    @field_validator("delta")
    @classmethod
    def valid_delta(cls, value: int) -> int:
        if value == 0 or value % 120:
            raise ValueError("Use nonzero multiples of 120 wheel units.")
        return value


class TypeAction(StrictModel):
    kind: Literal["type"] = "type"
    target: WindowRef
    text: str = Field(min_length=1, max_length=1000)

    @field_validator("text")
    @classmethod
    def printable_only(cls, value: str) -> str:
        if not all(c.isprintable() for c in value):
            raise ValueError("Use printable text only; separate navigation keys are supported.")
        return value


class KeyAction(StrictModel):
    kind: Literal["key"] = "key"
    target: WindowRef
    key: Literal["tab", "escape", "left", "right", "up", "down", "home", "end", "enter"]


Action = Annotated[LaunchAction | ClickAction | ScrollAction | TypeAction | KeyAction, Field(discriminator="kind")]


class Result(StrictModel):
    status: Literal["preview", "cancelled", "executed"]
    summary: str
