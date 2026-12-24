"""Original Windows adapter: Win32 calls, local capture and optional UIA discovery."""
import ctypes as C
from ctypes import wintypes as W
from io import BytesIO
import os
from pathlib import Path
import subprocess
import sys
from threading import Event
from time import monotonic
import re

from .controller import DesktopError, check_cancelled
from .models import Bounds, UIControl, WindowInfo, WindowRef


ULONG_PTR = C.c_size_t


class MOUSEINPUT(C.Structure):
    _fields_ = [
        ("dx", W.LONG), ("dy", W.LONG), ("mouseData", W.DWORD),
        ("dwFlags", W.DWORD), ("time", W.DWORD), ("dwExtraInfo", ULONG_PTR),
    ]


class KEYBDINPUT(C.Structure):
    _fields_ = [
        ("wVk", W.WORD), ("wScan", W.WORD), ("dwFlags", W.DWORD),
        ("time", W.DWORD), ("dwExtraInfo", ULONG_PTR),
    ]


class HARDWAREINPUT(C.Structure):
    _fields_ = [("uMsg", W.DWORD), ("wParamL", W.WORD), ("wParamH", W.WORD)]


class InputData(C.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("hi", HARDWAREINPUT)]


class INPUT(C.Structure):
    _fields_ = [("type", W.DWORD), ("data", InputData)]


KEYS = {
    "tab": 0x09, "escape": 0x1B, "left": 0x25, "up": 0x26,
    "right": 0x27, "down": 0x28, "home": 0x24, "end": 0x23, "enter": 0x0D,
}
APPS = {"notepad": "notepad.exe", "calculator": "calc.exe"}


class WindowsDriver:
    def __init__(self):
        if sys.platform != "win32":
            raise DesktopError("Phase 1 currently supports Windows only.")
        self.user = C.WinDLL("user32", use_last_error=True)
        self._declare()
        # Use physical screen coordinates (including mixed-DPI monitors).
        set_dpi = getattr(self.user, "SetProcessDpiAwarenessContext", None)
        if set_dpi:
            set_dpi.argtypes = [C.c_void_p]
            set_dpi.restype = W.BOOL
            set_dpi(C.c_void_p(-4))  # Per-monitor aware v2; may already be configured.
        self._physical_coordinates = False
        get_context = getattr(self.user, "GetThreadDpiAwarenessContext", None)
        get_awareness = getattr(self.user, "GetAwarenessFromDpiAwarenessContext", None)
        if get_context and get_awareness:
            get_context.argtypes = []
            get_context.restype = C.c_void_p
            get_awareness.argtypes = [C.c_void_p]
            get_awareness.restype = C.c_int
            self._physical_coordinates = get_awareness(get_context()) == 2

    def _require_physical_coordinates(self) -> None:
        if not self._physical_coordinates:
            raise DesktopError("Per-monitor DPI awareness is unavailable; coordinate operation blocked.")

    def _declare(self):
        u = self.user
        self.enum_proc = C.WINFUNCTYPE(W.BOOL, W.HWND, W.LPARAM)
        signatures = {
            "EnumWindows": ([self.enum_proc, W.LPARAM], W.BOOL),
            "IsWindow": ([W.HWND], W.BOOL),
            "IsWindowVisible": ([W.HWND], W.BOOL),
            "IsIconic": ([W.HWND], W.BOOL),
            "GetWindowTextLengthW": ([W.HWND], C.c_int),
            "GetWindowTextW": ([W.HWND, W.LPWSTR, C.c_int], C.c_int),
            "GetWindowRect": ([W.HWND, C.POINTER(W.RECT)], W.BOOL),
            "GetWindowThreadProcessId": ([W.HWND, C.POINTER(W.DWORD)], W.DWORD),
            "GetForegroundWindow": ([], W.HWND),
            "SetForegroundWindow": ([W.HWND], W.BOOL),
            "ShowWindow": ([W.HWND, C.c_int], W.BOOL),
            "SetCursorPos": ([C.c_int, C.c_int], W.BOOL),
            "GetCursorPos": ([C.POINTER(W.POINT)], W.BOOL),
            "WindowFromPoint": ([W.POINT], W.HWND),
            "GetAncestor": ([W.HWND, W.UINT], W.HWND),
            "GetSystemMetrics": ([C.c_int], C.c_int),
            "SendInput": ([W.UINT, C.POINTER(INPUT), C.c_int], W.UINT),
        }
        for name, (args, result) in signatures.items():
            func = getattr(u, name)
            func.argtypes = args
            func.restype = result

    def _describe(self, hwnd: int) -> WindowInfo:
        u = self.user
        if not u.IsWindow(hwnd) or not u.IsWindowVisible(hwnd):
            raise DesktopError("Window is no longer visible.")
        pid = W.DWORD()
        if not u.GetWindowThreadProcessId(hwnd, C.byref(pid)) or not pid.value:
            raise DesktopError("Cannot identify window owner.")
        count = u.GetWindowTextLengthW(hwnd)
        title = C.create_unicode_buffer(count + 1)
        u.GetWindowTextW(hwnd, title, count + 1)
        rect = W.RECT()
        if not u.GetWindowRect(hwnd, C.byref(rect)):
            raise DesktopError("Cannot read window bounds.")
        return WindowInfo(
            ref=WindowRef(hwnd=hwnd, pid=pid.value),
            title=title.value,
            bounds=Bounds(left=rect.left, top=rect.top, right=rect.right, bottom=rect.bottom),
        )

    def describe(self, target: WindowRef) -> WindowInfo:
        info = self._describe(target.hwnd)
        if info.ref != target:
            raise DesktopError("Window identity changed.")
        return info

    def windows(self) -> list[WindowInfo]:
        result = []

        @self.enum_proc
        def callback(hwnd, _):
            try:
                info = self._describe(int(hwnd))
                if info.title:
                    result.append(info)
            except DesktopError:
                pass
            return True

        if not self.user.EnumWindows(callback, 0):
            raise DesktopError("Window enumeration failed.")
        return result

    def foreground_window(self) -> WindowInfo | None:
        hwnd = self.user.GetForegroundWindow()
        if not hwnd:
            return None
        try:
            return self._describe(int(hwnd))
        except DesktopError:
            return None

    def installed_apps(self):
        from .discovery import installed_apps
        return installed_apps()

    def builtin_apps(self):
        from .discovery import builtin_apps
        return builtin_apps()

    def launch_installed(self, app, stop: Event) -> None:
        from .discovery import launch_installed
        launch_installed(self, app, stop)

    def verify_launch(self, app, stop: Event):
        """Require an actual matching visible window rather than trusting process dispatch."""
        ident=app['id']
        executables={'builtin:notepad':{'notepad.exe'},'builtin:calculator':{'calc.exe','calculatorapp.exe'},'builtin:settings':{'systemsettings.exe'}}.get(ident,set())
        if ident.startswith('exe:'): executables={Path(ident[4:]).name.casefold()}
        normalize=lambda text:' '.join(re.findall(r'\w+',text.casefold()))
        name=normalize(app['name'])
        match_seen=False
        identity_unavailable=False
        until=monotonic()+7
        while monotonic()<until:
            check_cancelled(stop)
            for w in self.windows():
                if executables:
                    try: match=self._process_executable(w.ref.pid) in executables
                    except DesktopError:
                        match=False
                        if name and (' '+name+' ') in (' '+normalize(w.title)+' '): identity_unavailable=True
                else:
                    match=bool(name and (' '+name+' ') in (' '+normalize(w.title)+' '))
                if match:
                    match_seen=True
                    try: self.activate(w.ref,stop)
                    except DesktopError: continue
                    return w
            stop.wait(.2)
        if match_seen:
            raise DesktopError('Found '+app['name']+' but Windows refused foreground activation. Select the app window, then retry.')
        if identity_unavailable:
            raise DesktopError('Found a possible '+app['name']+' window, but Windows denied process identity access. Run AeroDesk and the target app at the same privilege level.')
        raise DesktopError('Windows received the launch request, but AeroDesk could not verify '+app['name']+' in the foreground.')

    def _process_executable(self, pid: int) -> str:
        kernel = C.WinDLL("kernel32", use_last_error=True)
        kernel.OpenProcess.argtypes = [W.DWORD, W.BOOL, W.DWORD]
        kernel.OpenProcess.restype = W.HANDLE
        kernel.QueryFullProcessImageNameW.argtypes = [W.HANDLE, W.DWORD, W.LPWSTR, C.POINTER(W.DWORD)]
        kernel.QueryFullProcessImageNameW.restype = W.BOOL
        kernel.CloseHandle.argtypes = [W.HANDLE]
        handle = kernel.OpenProcess(0x1000, False, pid)
        if not handle:
            raise DesktopError("Cannot identify target process.")
        try:
            size = W.DWORD(1024)
            buf = C.create_unicode_buffer(size.value)
            if not kernel.QueryFullProcessImageNameW(handle, 0, buf, C.byref(size)):
                raise DesktopError("Cannot identify target process.")
            return Path(buf.value).name.lower()
        finally:
            kernel.CloseHandle(handle)

    def navigate(self, target: WindowRef, url: str, stop: Event) -> None:
        from .general import safe_url
        safe_url(url)
        if self._process_executable(target.pid) not in {"chrome.exe", "msedge.exe", "firefox.exe", "brave.exe", "opera.exe", "vivaldi.exe"}:
            raise DesktopError("Focus a supported browser before navigating.")
        self.activate(target, stop)
        self._foreground(target)
        check_cancelled(stop)
        self._send([self._keyboard(0x11), self._keyboard(0x4C), self._keyboard(0x4C, flags=2), self._keyboard(0x11, flags=2)])
        self.type_text(target, url, stop)
        self.press(target, "enter", stop)

    def _foreground(self, target: WindowRef) -> WindowInfo:
        info = self.describe(target)
        if self.user.GetForegroundWindow() != target.hwnd:
            raise DesktopError("Selected window is not foreground; input was blocked.")
        if self.user.IsIconic(target.hwnd):
            raise DesktopError("Selected window is minimized.")
        return info

    def activate(self, target: WindowRef, stop: Event) -> None:
        check_cancelled(stop)
        self.describe(target)
        if self.user.IsIconic(target.hwnd):
            self.user.ShowWindow(target.hwnd, 9)  # SW_RESTORE
        if self.user.GetForegroundWindow() != target.hwnd:
            self.user.SetForegroundWindow(target.hwnd)
        check_cancelled(stop)
        self._foreground(target)  # Windows may refuse activation; never force it.

    def launch(self, app: str, stop: Event) -> None:
        check_cancelled(stop)
        executable = APPS.get(app)
        if executable is None:
            raise DesktopError("Application not allowed.")
        path = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / executable
        if not path.is_file():
            raise DesktopError("Application is unavailable on this Windows installation.")
        subprocess.Popen([str(path)], shell=False)

    def _send(self, events: list[INPUT]) -> None:
        array = (INPUT * len(events))(*events)
        if self.user.SendInput(len(events), array, C.sizeof(INPUT)) != len(events):
            raise DesktopError("Windows rejected some input events (possibly UIPI).")

    def _check_point(self, target: WindowRef, x: int, y: int) -> None:
        self._require_physical_coordinates()
        info = self._foreground(target)
        if not info.bounds.contains(x, y):
            raise DesktopError("Point is no longer within the selected window.")
        hit = self.user.WindowFromPoint(W.POINT(x, y))
        if not hit or self.user.GetAncestor(hit, 2) != target.hwnd:
            raise DesktopError("Another window covers the requested point.")

    def click(self, target: WindowRef, x: int, y: int, stop: Event) -> None:
        check_cancelled(stop)
        self._check_point(target, x, y)
        if not self.user.SetCursorPos(x, y):
            raise DesktopError("Could not move the pointer.")
        check_cancelled(stop)
        point = W.POINT()
        if not self.user.GetCursorPos(C.byref(point)) or (point.x, point.y) != (x, y):
            raise DesktopError("Pointer moved; click cancelled.")
        self._check_point(target, x, y)
        self._send([
            INPUT(type=0, data=InputData(mi=MOUSEINPUT(dwFlags=0x0002))),
            INPUT(type=0, data=InputData(mi=MOUSEINPUT(dwFlags=0x0004))),
        ])

    def scroll(self, target: WindowRef, x: int, y: int, delta: int, stop: Event) -> None:
        check_cancelled(stop)
        self._check_point(target, x, y)
        if not self.user.SetCursorPos(x, y):
            raise DesktopError("Could not move the pointer.")
        check_cancelled(stop)
        point = W.POINT()
        if not self.user.GetCursorPos(C.byref(point)) or (point.x, point.y) != (x, y):
            raise DesktopError("Pointer moved; scroll cancelled.")
        self._check_point(target, x, y)
        self._send([INPUT(type=0, data=InputData(mi=MOUSEINPUT(
            dwFlags=0x0800, mouseData=delta & 0xffffffff)))])

    @staticmethod
    def _keyboard(vk: int, scan: int = 0, flags: int = 0) -> INPUT:
        return INPUT(type=1, data=InputData(ki=KEYBDINPUT(wVk=vk, wScan=scan, dwFlags=flags)))

    def type_text(self, target: WindowRef, text: str, stop: Event) -> None:
        for char in text:
            check_cancelled(stop)
            self._foreground(target)  # Recheck between each character.
            raw = char.encode("utf-16-le")
            events = []
            for i in range(0, len(raw), 2):
                unit = int.from_bytes(raw[i:i + 2], "little")
                events.extend([self._keyboard(0, unit, 0x0004), self._keyboard(0, unit, 0x0006)])
            self._send(events)

    def press(self, target: WindowRef, key: str, stop: Event) -> None:
        check_cancelled(stop)
        self._foreground(target)
        if key not in KEYS:
            raise DesktopError("Key not allowed.")
        vk = KEYS[key]
        extended = 1 if key in {"left", "right", "up", "down", "home", "end"} else 0
        self._send([self._keyboard(vk, flags=extended), self._keyboard(vk, flags=extended | 2)])

    def capture(self, target: WindowRef) -> bytes:
        self._require_physical_coordinates()
        from PIL import ImageGrab
        b = self._foreground(target).bounds
        # Restrict to the visible virtual desktop; do not return a whole-screen image.
        u = self.user
        left, top = u.GetSystemMetrics(76), u.GetSystemMetrics(77)
        right, bottom = left + u.GetSystemMetrics(78), top + u.GetSystemMetrics(79)
        if not (left <= b.left < b.right <= right and top <= b.top < b.bottom <= bottom):
            raise DesktopError("Window must be fully on the visible desktop to capture.")
        image = ImageGrab.grab(bbox=(b.left, b.top, b.right, b.bottom), all_screens=True)
        if self._foreground(target).bounds != b:
            raise DesktopError("Window moved during capture; try again.")
        buffer = BytesIO()
        image.save(buffer, format="PNG")
        return buffer.getvalue()

    def controls(self, target: WindowRef) -> list[UIControl]:
        self.describe(target)
        try:
            from pywinauto import Desktop
        except ImportError as exc:
            raise DesktopError("Install the optional UIA dependency: pip install -e '.[uia]'") from exc
        try:
            root = Desktop(backend="uia").window(handle=target.hwnd).wrapper_object()
            controls = []
            for control in root.descendants(depth=3)[:100]:
                try:
                    info = control.element_info
                    # Do not inspect password controls or read editable field values.
                    if bool(info.element.CurrentIsPassword):
                        continue
                    kind = str(info.control_type)
                    name = "" if kind in {"Edit", "Document"} else str(info.name or "")
                    rect = info.rectangle
                    controls.append(UIControl(
                        name=name[:200], control_type=kind,
                        bounds=Bounds(left=rect.left, top=rect.top, right=rect.right, bottom=rect.bottom),
                    ))
                except Exception:
                    continue
            self.describe(target)
            return controls
        except Exception as exc:
            raise DesktopError("Could not inspect selected window via UI Automation.") from exc
