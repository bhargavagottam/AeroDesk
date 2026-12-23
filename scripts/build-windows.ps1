param([switch]$Voice)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$backend = Join-Path $root "backend"
$desktop = Join-Path $root "apps\desktop"
$python = Join-Path $backend ".venv\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $python)) { throw "Create backend\.venv first (Python 3.12 x64 recommended)." }
Push-Location $backend
try {
    $extras = if ($Voice) { ".[desktop,uia,voice,packaging]" } else { ".[desktop,uia,packaging]" }
    & $python -m pip install -e $extras
    if ($LASTEXITCODE -ne 0) { throw "Backend dependencies failed." }
    $args = @("-m","PyInstaller","--noconfirm","--onedir","--name","aerodesk-backend","--paths","src",
       "--collect-all","langgraph","--collect-all","langchain_core","--collect-all","langsmith","--collect-all","uvicorn",
       "--collect-all","websockets","--collect-all","pywinauto","--collect-all","comtypes")
    if ($Voice) { $args += @("--collect-all","faster_whisper","--collect-all","ctranslate2","--collect-all","av") }
    $args += "packaging/server_entry.py"
    & $python @args
    if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed." }
} finally { Pop-Location }
Push-Location $desktop
try {
    npm install
    if ($LASTEXITCODE -ne 0) { throw "Desktop dependencies failed." }
    npm run dist:win
    if ($LASTEXITCODE -ne 0) { throw "Installer build failed." }
} finally { Pop-Location }
Write-Host "Installer output: $desktop\release (unsigned development artifact)"
