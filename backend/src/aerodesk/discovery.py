"""Discover user-installed Windows applications; only launch returned catalog entries."""
import json
import os
from pathlib import Path
import subprocess
from threading import Event, Lock, Thread
from time import monotonic
from .controller import DesktopError, check_cancelled


def builtin_apps():
    return [
        {"name": "Windows Settings", "id": "builtin:settings"},
        {"name": "Notepad", "id": "builtin:notepad"},
        {"name": "Calculator", "id": "builtin:calculator"},
    ]


def quick_apps():
    """Read registered applications and Start menu shortcuts without blocking on PowerShell."""
    found=builtin_apps()
    seen={a["name"].casefold() for a in found}
    def add(name, ident):
        if name and name.casefold() not in seen and len(found)<400:
            found.append({"name":name[:160],"id":ident});seen.add(name.casefold())
    for env in ("APPDATA","PROGRAMDATA"):
        root=os.getenv(env)
        if not root: continue
        folder=Path(root)/"Microsoft"/"Windows"/"Start Menu"/"Programs"
        try:
            for link in folder.rglob("*.lnk"):
                if link.is_file(): add(link.stem,"shortcut:"+str(link))
        except OSError: pass
    try:
        import winreg
        for hive in (winreg.HKEY_CURRENT_USER,winreg.HKEY_LOCAL_MACHINE):
            for flags in (winreg.KEY_READ|winreg.KEY_WOW64_64KEY,winreg.KEY_READ|winreg.KEY_WOW64_32KEY):
                try:
                    with winreg.OpenKey(hive,r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths",0,flags) as key:
                        for i in range(winreg.QueryInfoKey(key)[0]):
                            try:
                                name=winreg.EnumKey(key,i)
                                with winreg.OpenKey(key,name) as sub:
                                    raw=winreg.QueryValueEx(sub,None)[0]
                                if not isinstance(raw,str): continue
                                exe=Path(os.path.expandvars(raw.strip('"')))
                                if exe.is_absolute() and exe.suffix.casefold()=='.exe' and exe.is_file():
                                    add(Path(name).stem,"exe:"+str(exe))
                            except OSError: continue
                except OSError: continue
    except ImportError: pass
    return found


_cache_lock=Lock()
_store_apps=[]
_last_refresh=-1000.0


def _refresh_store():
    global _store_apps
    root = Path(os.environ.get("SystemRoot", r"C:\Windows"))
    ps = root / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
    found=[]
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
    with _cache_lock: _store_apps=found[:400]


def installed_apps():
    global _last_refresh
    found=quick_apps()
    with _cache_lock:
        if monotonic()-_last_refresh>120:
            _last_refresh=monotonic()
            Thread(target=_refresh_store,daemon=True).start()
        cached=list(_store_apps)
    seen={a['name'].casefold() for a in found}
    return (found+[a for a in cached if a['name'].casefold() not in seen])[:400]


def launch_installed(driver, app, stop: Event):
    check_cancelled(stop)
    ident = app["id"]
    if ident == "builtin:settings":
        os.startfile("ms-settings:")
        return
    if ident.startswith("builtin:"):
        driver.launch(ident.split(":",1)[1], stop)
        return
    if ident.startswith(("shortcut:","exe:")):
        kind,raw=ident.split(":",1)
        path=Path(raw)
        expected=".lnk" if kind=="shortcut" else ".exe"
        if not path.is_absolute() or path.suffix.casefold()!=expected or not path.is_file():
            raise DesktopError("The installed application is no longer available.")
        if kind=="shortcut": os.startfile(str(path))
        else: subprocess.Popen([str(path)],shell=False)
        return
    root = Path(os.environ.get("SystemRoot", r"C:\Windows"))
    # AppUserModelID came from the OS catalog, not from a model or command line.
    subprocess.Popen([str(root / "explorer.exe"), "shell:AppsFolder\\" + ident], shell=False)
