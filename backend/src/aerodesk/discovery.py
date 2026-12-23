"""Discover user-installed Windows applications; only launch returned catalog entries."""
import json
import os
from pathlib import Path
import subprocess
from threading import Event
from .controller import DesktopError, check_cancelled


def installed_apps():
    root = Path(os.environ.get("SystemRoot", r"C:\Windows"))
    ps = root / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
    found = [
        {"name": "Windows Settings", "id": "builtin:settings"},
        {"name": "Notepad", "id": "builtin:notepad"},
        {"name": "Calculator", "id": "builtin:calculator"},
    ]
    try:
        result = subprocess.run(
            [str(ps), "-NoProfile", "-NonInteractive", "-Command",
             "[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false); Get-StartApps | Select-Object Name,AppID | ConvertTo-Json -Compress"],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=8, creationflags=subprocess.CREATE_NO_WINDOW, check=True,
        )
        rows = json.loads(result.stdout)
        if isinstance(rows, dict):
            rows = [rows]
        for row in rows:
            name, ident = row.get("Name"), row.get("AppID")
            if isinstance(name, str) and isinstance(ident, str) and name and ident:
                if not any(c in ident for c in '\r\n"') and len(ident) < 512:
                    found.append({"name": name[:160], "id": ident})
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return found[:400]


def launch_installed(driver, app, stop: Event):
    check_cancelled(stop)
    ident = app["id"]
    if ident == "builtin:settings":
        os.startfile("ms-settings:")
        return
    if ident.startswith("builtin:"):
        driver.launch(ident.split(":",1)[1], stop)
        return
    root = Path(os.environ.get("SystemRoot", r"C:\Windows"))
    # AppUserModelID came from the OS catalog, not from a model or command line.
    subprocess.Popen([str(root / "explorer.exe"), "shell:AppsFolder\\" + ident], shell=False)
