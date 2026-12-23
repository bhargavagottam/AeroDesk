import tempfile
import unittest
from pathlib import Path
from pydantic import TypeAdapter, ValidationError

from aerodesk.controller import Cancelled, DesktopError, DesktopSession
from aerodesk.models import Action, Bounds, ClickAction, LaunchAction, TypeAction, WindowInfo, WindowRef


REF = WindowRef(hwnd=100, pid=20)
INFO = WindowInfo(ref=REF, title="Test", bounds=Bounds(left=0, top=0, right=300, bottom=200))


class FakeDesktop:
    def __init__(self):
        self.events = []
        self.info = INFO

    def windows(self):
        return [self.info]

    def describe(self, target):
        if self.info.ref != target:
            raise DesktopError("Stale window")
        return self.info

    def controls(self, target):
        return []

    def capture(self, target):
        return b"fake PNG"

    def launch(self, app, stop):
        self.events.append(("launch", app))

    def activate(self, target, stop):
        self.events.append(("activate", target))

    def click(self, target, x, y, stop):
        self.events.append(("click", x, y))

    def type_text(self, target, text, stop):
        self.events.append(("type", text))

    def press(self, target, key, stop):
        self.events.append(("key", key))


class SessionTests(unittest.TestCase):
    def setUp(self):
        self.driver = FakeDesktop()
        self.session = DesktopSession(self.driver)
        self.click = ClickAction(target=REF, x=20, y=30)

    def test_preview_is_default(self):
        self.assertEqual(self.session.run(self.click).status, "preview")
        self.assertEqual(self.driver.events, [])

    def test_live_needs_approval(self):
        self.assertEqual(self.session.run(self.click, execute=True).status, "cancelled")
        self.assertEqual(self.driver.events, [])

    def test_denial_has_no_side_effects(self):
        self.assertEqual(self.session.run(self.click, execute=True, approve=lambda _: False).status, "cancelled")
        self.assertEqual(self.driver.events, [])

    def test_approved_action(self):
        self.assertEqual(self.session.run(self.click, execute=True, approve=lambda _: True).status, "executed")
        self.assertEqual(self.driver.events, [("activate", REF), ("click", 20, 30)])

    def test_outside_bounds(self):
        with self.assertRaises(DesktopError):
            self.session.run(ClickAction(target=REF, x=300, y=5), execute=True, approve=lambda _: True)
        self.assertEqual(self.driver.events, [])

    def test_cancel_during_approval(self):
        def approve(_):
            self.session.cancel()
            return True
        with self.assertRaises(Cancelled):
            self.session.run(self.click, execute=True, approve=approve)
        self.assertEqual(self.driver.events, [])

    def test_sticky_stop(self):
        self.session.cancel()
        with self.assertRaises(Cancelled):
            self.session.run(self.click)

    def test_stale_identity_after_approval(self):
        def approve(_):
            self.driver.info = INFO.model_copy(update={"ref": WindowRef(hwnd=100, pid=21)})
            return True
        with self.assertRaises(DesktopError):
            self.session.run(self.click, execute=True, approve=approve)
        self.assertEqual(self.driver.events, [])

    def test_changed_title_after_approval(self):
        def approve(_):
            self.driver.info = INFO.model_copy(update={"title": "Other"})
            return True
        with self.assertRaises(DesktopError):
            self.session.run(self.click, execute=True, approve=approve)
        self.assertEqual(self.driver.events, [])

    def test_moved_window_after_approval(self):
        def approve(_):
            self.driver.info = INFO.model_copy(update={"bounds": Bounds(left=1, top=1, right=301, bottom=201)})
            return True
        with self.assertRaises(DesktopError):
            self.session.run(self.click, execute=True, approve=approve)
        self.assertEqual(self.driver.events, [])

    def test_launch_is_preview_by_default(self):
        self.assertEqual(self.session.run(LaunchAction(app="notepad")).status, "preview")
        self.assertEqual(self.driver.events, [])

    def test_capture_cannot_overwrite(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "capture.png"
            self.session.save_capture(REF, path)
            self.assertEqual(path.read_bytes(), b"fake PNG")
            with self.assertRaises(DesktopError):
                self.session.save_capture(REF, path)

    def test_capture_rejects_wrong_extension(self):
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaises(DesktopError):
                self.session.save_capture(REF, Path(folder) / "capture.txt")

    def test_action_validation(self):
        adapter = TypeAdapter(Action)
        with self.assertRaises(ValidationError):
            adapter.validate_python({"kind": "launch", "app": "powershell"})
        with self.assertRaises(ValidationError):
            adapter.validate_python({"kind": "click", "target": {"hwnd": 100, "pid": 20}, "x": "20", "y": 30})
        with self.assertRaises(ValidationError):
            TypeAction(target=REF, text="malicious\ncommand")


if __name__ == "__main__":
    unittest.main()
