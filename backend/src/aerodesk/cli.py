"""Local interactive test harness. Preview is the default for all input."""
import argparse
from pathlib import Path
import sys

from .controller import DesktopError, DesktopSession
from .models import ClickAction, KeyAction, LaunchAction, TypeAction, WindowRef


def _int(value: str) -> int:
    return int(value, 0)


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="aerodesk", description="Phase 1 Windows desktop tools")
    sub = p.add_subparsers(dest="command", required=True)

    def target(name, help_text):
        command = sub.add_parser(name, help=help_text)
        command.add_argument("--hwnd", type=_int, required=True, help="Window handle from windows")
        command.add_argument("--pid", type=int, required=True, help="Owner process ID from windows")
        return command

    sub.add_parser("windows", help="List visible titled windows")
    target("inspect", "Inspect UI Automation control metadata")
    target("capture", "Capture selected foreground window locally").add_argument(
        "--out", required=True, type=Path)
    launch = sub.add_parser("launch", help="Launch an allowlisted app")
    launch.add_argument("app", choices=["notepad", "calculator"])
    click = target("click", "Click an absolute desktop coordinate")
    click.add_argument("--x", required=True, type=int)
    click.add_argument("--y", required=True, type=int)
    write = target("type", "Enter printable text (not credentials)")
    write.add_argument("--text", required=True)
    key = target("key", "Press a single allowlisted navigation key")
    key.add_argument("key", choices=["tab", "escape", "left", "right", "up", "down", "home", "end", "enter"])
    for command in (launch, click, write, key):
        command.add_argument("--execute", action="store_true", help="Request live action with confirmation")
    return p


def _approve(summary: str) -> bool:
    print(summary)
    return input("Execute this exact action? Type YES: ").strip() == "YES"


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    session = None
    try:
        from .windows import WindowsDriver
        driver = WindowsDriver()
        session = DesktopSession(driver)
        if args.command == "windows":
            for info in driver.windows():
                print(info.model_dump_json())
            return 0
        target = None
        if args.command != "launch":
            target = WindowRef(hwnd=args.hwnd, pid=args.pid)
        if args.command == "inspect":
            for item in driver.controls(target):
                print(item.model_dump_json())
            return 0
        if args.command == "capture":
            if not _approve(f"Capture selected window locally to {args.out}"):
                print("Capture cancelled.")
                return 1
            print(session.save_capture(target, args.out))
            return 0
        if args.command == "launch":
            action = LaunchAction(app=args.app)
        elif args.command == "click":
            action = ClickAction(target=target, x=args.x, y=args.y)
        elif args.command == "type":
            action = TypeAction(target=target, text=args.text)
        else:
            action = KeyAction(target=target, key=args.key)
        result = session.run(action, execute=args.execute, approve=_approve)
        print(result.model_dump_json())
        return 0 if result.status != "cancelled" else 1
    except KeyboardInterrupt:
        if session:
            session.cancel()
        print("Stopped. Already executed input cannot be undone.", file=sys.stderr)
        return 130
    except (DesktopError, ValueError, OSError) as exc:
        print(f"AeroDesk: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
