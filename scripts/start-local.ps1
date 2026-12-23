param(
    [ValidateSet('qwen3-vl:4b-instruct','qwen3-vl:8b-instruct','qwen3.5:4b','qwen3.5:9b')][string]$Model = 'qwen3-vl:4b-instruct',
    [ValidateSet('base.en','small.en','base','small')][string]$Whisper = 'small.en'
)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$env:AERODESK_PYTHON = Join-Path $root 'backend\.venv-local\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $env:AERODESK_PYTHON)) { throw 'Run scripts\setup-local.ps1 first to create the Python 3.12 environment.' }
$env:AERODESK_PROVIDER = 'local'
$env:AERODESK_BASE_URL = 'http://127.0.0.1:11434/v1'
$env:AERODESK_MODEL = $Model
$env:AERODESK_WHISPER_MODEL = Join-Path $env:LOCALAPPDATA "AeroDesk\models\faster-whisper-$Whisper"
if (-not (Test-Path -LiteralPath (Join-Path $env:AERODESK_WHISPER_MODEL 'model.bin') -PathType Leaf) -or
    -not (Test-Path -LiteralPath (Join-Path $env:AERODESK_WHISPER_MODEL 'config.json') -PathType Leaf)) {
    throw 'Whisper download is incomplete. Run scripts\setup-local.ps1 first.'
}
try { $available = Invoke-RestMethod -Uri 'http://127.0.0.1:11434/api/tags' -TimeoutSec 5 }
catch { throw 'Ollama is not running. Launch Ollama for Windows first.' }
if ($Model -notin $available.models.name) { throw "Model $Model not installed. Run setup-local.ps1 first." }
Push-Location (Join-Path $root 'apps\desktop')
try {
    if (-not (Test-Path -LiteralPath 'node_modules')) { npm install; if ($LASTEXITCODE -ne 0) { throw 'npm install failed.' } }
    npm start
} finally { Pop-Location }
