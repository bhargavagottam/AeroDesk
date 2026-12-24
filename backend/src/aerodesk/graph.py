"""Bounded observe -> reason -> validate graph; approvals stay outside model control."""
from threading import Event
from typing import TypedDict
from .agent_models import Decision, Observation, TaskRequest
from .controller import DesktopDriver, DesktopError, check_cancelled
from .models import ClickAction, ScrollAction, KeyAction, LaunchAction, TypeAction
from .provider import Planner


def local_decision(req: TaskRequest) -> Decision | None:
    text = req.prompt.strip()
    lower = text.lower()
    if lower in {"open notepad", "open calculator"}:
        app = lower.split()[-1]
        if req.mode == "guide":
            return Decision(kind="answer", message=f"Open {app} from the Windows Start menu.")
        return Decision(kind="launch", app=app, message=f"Open {app}.")
    if lower in {"scroll down", "scroll up"} and req.mode == "agent":
        return Decision(kind="scroll", x=500, y=500, delta=-360 if lower.endswith("down") else 360, message="Scroll in the selected window.")
    if lower.startswith("type ") and req.mode == "agent":
        return Decision(kind="type", text=text[5:], message="Enter the requested text.")
    if lower in {"press enter", "press tab", "press escape", "press left", "press right", "press up", "press down", "press home", "press end"} and req.mode == "agent":
        return Decision(kind="key", key=lower.split()[-1], message="Press the requested key.")
    if lower in {"help", "what can you do?"}:
        return Decision(kind="answer", message="Local commands: open notepad, open calculator, type <text>, scroll up/down, press <navigation key>. Configure a vision provider for screen analysis.")
    return None


def action_for(req: TaskRequest, obs: Observation, decision: Decision):
    """Convert normalized 0..999 units into the exact selected window's coordinates."""
    if decision.kind in {"answer", "finish"}:
        return None, None
    if req.mode == "guide" and decision.kind != "guide":
        raise DesktopError("Guide mode cannot propose live input.")
    if decision.kind == "launch":
        # App launches are only allowed for literal user's local commands.
        expected = local_decision(req)
        if expected is None or expected != decision:
            raise DesktopError("Model-initiated app launch is not supported in this release.")
        return LaunchAction(app=decision.app), None
    if req.target is None or obs.bounds is None:
        raise DesktopError("Select a target window first.")
    if decision.kind in {"click", "guide", "scroll"}:
        b = obs.bounds
        if b.right <= b.left or b.bottom <= b.top:
            raise DesktopError("Invalid target bounds.")
        x = b.left + (b.right - b.left - 1) * decision.x // 999
        y = b.top + (b.bottom - b.top - 1) * decision.y // 999
        if decision.kind == "guide":
            return None, {"x": x, "y": y}
        if decision.kind == "scroll":
            return ScrollAction(target=req.target, x=x, y=y, delta=decision.delta), None
        return ClickAction(target=req.target, x=x, y=y), None
    if decision.kind == "type":
        return TypeAction(target=req.target, text=decision.text), None
    if decision.kind == "key":
        return KeyAction(target=req.target, key=decision.key), None
    raise DesktopError("Unsupported decision.")


class State(TypedDict, total=False):
    observation: Observation
    decision: Decision
    action: object
    marker: dict | None


class StepGraph:
    def __init__(self, driver: DesktopDriver, planner: Planner | None):
        self.driver, self.planner = driver, planner
        try:
            from langgraph.graph import END, START, StateGraph
            self._langgraph = (START, END, StateGraph)
        except ImportError:
            self._langgraph = None

    @property
    def engine(self):
        return "LangGraph" if self._langgraph else "local pipeline"

    def run(self, req: TaskRequest, history: list[str], stop: Event, local_done: bool = False):
        local = local_decision(req) if not local_done else None

        def observe(_):
            check_cancelled(stop)
            obs = Observation()
            if req.target:
                info = self.driver.describe(req.target)
                obs.title, obs.bounds = info.title, info.bounds
                # Built-in commands remain local even when a model is configured.
                if local is None and req.share_screen:
                    self.driver.activate(req.target, stop)
                    obs.image = self.driver.capture(req.target)
                    if len(obs.image) > 15 * 1024 * 1024:
                        raise DesktopError("Capture too large; resize the test window.")
                    if self.driver.describe(req.target) != info:
                        raise DesktopError("Window changed during observation.")
                if local is None and req.share_controls:
                    obs.controls = self.driver.controls(req.target)
            return {"observation": obs}

        def reason(state):
            check_cancelled(stop)
            if local is not None:
                return {"decision": local}
            if self.planner is None:
                return {"decision": Decision(kind="answer", message="No vision provider configured. Try a local command or configure a model in the launch environment.")}
            if req.target is None:
                raise DesktopError("Select a target window for model-assisted tasks.")
            if not (req.share_screen or req.share_controls):
                raise DesktopError("Enable screenshot or control sharing for this model-assisted task.")
            return {"decision": self.planner.propose(req, state["observation"], history)}

        def validate(state):
            check_cancelled(stop)
            action, marker = action_for(req, state["observation"], state["decision"])
            return {"action": action, "marker": marker}

        if self._langgraph:
            START, END, StateGraph = self._langgraph
            graph = StateGraph(State)
            for name, node in (("observe", observe), ("reason", reason), ("validate", validate)):
                graph.add_node(name, node)
            graph.add_edge(START, "observe")
            graph.add_edge("observe", "reason")
            graph.add_edge("reason", "validate")
            graph.add_edge("validate", END)
            # Disable automatic tracing of graph state (including screenshot bytes).
            from langsmith import tracing_context
            with tracing_context(enabled=False):
                return graph.compile().invoke({}, config={"recursion_limit": 8})
        # Explicit offline fallback, not advertised as LangGraph.
        state = observe({})
        state.update(reason(state))
        state.update(validate(state))
        return state
