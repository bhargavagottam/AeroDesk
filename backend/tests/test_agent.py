import threading
import unittest
from pydantic import ValidationError
from aerodesk.agent_models import Decision, Observation, TaskRequest
from aerodesk.controller import DesktopError
from aerodesk.graph import action_for, local_decision
from aerodesk.models import Bounds, WindowRef
from aerodesk.provider import CompatiblePlanner
from aerodesk.tasks import TaskManager
from test_controller import FakeDesktop, REF, INFO


class Driver(FakeDesktop):
    def capture(self, target):
        self.events.append(("capture", target))
        return b"synthetic"
    def scroll(self, target, x, y, delta, stop):
        self.events.append(("scroll", x, y, delta))


class Planner:
    def __init__(self, decisions):
        self.decisions = iter(decisions)
        self.calls = 0
    def propose(self, request, obs, history):
        self.calls += 1
        return next(self.decisions)


class AgentTests(unittest.TestCase):
    def setUp(self):
        self.driver = Driver()

    def test_local_commands_do_not_use_model_or_capture(self):
        model = Planner([])
        m = TaskManager(self.driver, model)
        s = m.start(TaskRequest(prompt="open notepad", mode="agent", target=REF, share_screen=True))
        self.assertEqual(s["status"], "approval")
        self.assertEqual(model.calls, 0)
        self.assertEqual(self.driver.events, [])
        s = m.approve(s["id"], s["revision"])
        self.assertEqual(s["status"], "completed")
        self.assertEqual(self.driver.events, [("launch", "notepad")])

    def test_local_scroll(self):
        m = TaskManager(self.driver, None)
        s = m.start(TaskRequest(prompt="scroll down", mode="agent", target=REF))
        self.assertEqual(s["action"]["delta"], -360)
        s = m.approve(s["id"], s["revision"])
        self.assertEqual(s["status"], "completed")
        self.assertEqual(self.driver.events[-1][0], "scroll")

    def test_guide_never_executes(self):
        model = Planner([Decision(kind="guide", message="Point here", x=999, y=999)])
        m = TaskManager(self.driver, model)
        s = m.start(TaskRequest(prompt="where is the button?", target=REF, share_screen=True))
        self.assertEqual(s["status"], "completed")
        self.assertEqual(s["marker"], {"x": 299, "y": 199})
        self.assertNotIn("click", [e[0] for e in self.driver.events])
        self.assertNotIn("image", s)

    def test_guide_blocks_model_click(self):
        model = Planner([Decision(kind="click", message="Click", x=300, y=300)])
        s = TaskManager(self.driver, model).start(
            TaskRequest(prompt="show the button", target=REF, share_controls=True))
        self.assertEqual(s["status"], "error")
        self.assertEqual(self.driver.events, [])

    def test_model_requires_explicit_sharing(self):
        model = Planner([])
        s = TaskManager(self.driver, model).start(TaskRequest(prompt="explain", target=REF))
        self.assertEqual(s["status"], "error")
        self.assertEqual(model.calls, 0)

    def test_approval_revision_and_continuation(self):
        model = Planner([Decision(kind="type", message="Write text", text="hello"),
                         Decision(kind="finish", message="Review the typed text")])
        m = TaskManager(self.driver, model)
        s = m.start(TaskRequest(prompt="Write a greeting", mode="agent", target=REF, share_controls=True))
        self.assertEqual(s["status"], "approval")
        self.assertEqual(self.driver.events, [])
        with self.assertRaises(DesktopError):
            m.approve(s["id"], s["revision"]-1)
        old = s
        s = m.approve(s["id"], s["revision"])
        self.assertEqual(s["status"], "next")
        with self.assertRaises(DesktopError):
            m.approve(old["id"], old["revision"])
        s = m.advance(s["id"], s["revision"])
        self.assertEqual(s["status"], "completed")
        self.assertEqual(self.driver.events[-1], ("type", "hello"))

    def test_stop_blocks_pending_action(self):
        m = TaskManager(self.driver, None)
        s = m.start(TaskRequest(prompt="open notepad", mode="agent"))
        self.assertEqual(m.stop()["status"], "stopped")
        with self.assertRaises(DesktopError):
            m.approve(s["id"], s["revision"])
        self.assertEqual(self.driver.events, [])

    def test_stop_without_task(self):
        self.assertIsNone(TaskManager(self.driver, None).stop())

    def test_stop_while_planning(self):
        entered, release = threading.Event(), threading.Event()
        class Slow:
            def propose(self, req, obs, history):
                entered.set(); release.wait(3)
                return Decision(kind="type", message="Write", text="hi")
        m = TaskManager(self.driver, Slow())
        responses = []
        thread = threading.Thread(target=lambda: responses.append(m.start(
            TaskRequest(prompt="Write a greeting", mode="agent", target=REF, share_controls=True))))
        thread.start()
        try:
            self.assertTrue(entered.wait(2))
            self.assertEqual(m.stop()["status"], "stopped")
        finally:
            release.set()
            thread.join(5)
        self.assertEqual(responses[0]["status"], "stopped")
        self.assertEqual(self.driver.events, [])

    def test_moved_window_rejects_approval(self):
        m = TaskManager(self.driver, None)
        s = m.start(TaskRequest(prompt="type hello", mode="agent", target=REF))
        self.driver.info = INFO.model_copy(update={"bounds":Bounds(left=1,top=1,right=300,bottom=200)})
        s = m.approve(s["id"], s["revision"])
        self.assertEqual(s["status"], "error")
        self.assertEqual(self.driver.events, [])

    def test_decision_rejects_extra_and_invalid_data(self):
        for raw in [{"kind":"click","message":"click","x":1000,"y":20},
                    {"kind":"launch","message":"run","app":"powershell"},
                    {"kind":"answer","message":"hello","shell":"dir"}]:
            with self.assertRaises(ValidationError):
                Decision.model_validate(raw)

    def test_provider_url_validation(self):
        with self.assertRaises(DesktopError):
            CompatiblePlanner(base_url="http://example.com/v1",key="x",model="x",local=True)
        with self.assertRaises(DesktopError):
            CompatiblePlanner(base_url="http://example.com/v1",key="x",model="x",local=False)

    def test_invalid_capture_consent(self):
        with self.assertRaises(ValidationError):
            TaskRequest(prompt="test", share_screen=True)

    def test_nonlocal_model_launch_blocked(self):
        req = TaskRequest(prompt="do something",mode="agent",target=REF)
        with self.assertRaises(DesktopError):
            action_for(req, Observation(bounds=INFO.bounds),
                       Decision(kind="launch",message="Open calculator",app="calculator"))


if __name__ == "__main__":
    unittest.main()
