param(
    [ValidateSet('qwen3-vl:4b-instruct','qwen3-vl:8b-instruct','qwen3.5:4b','qwen3.5:9b')][string]$Model = 'qwen3-vl:4b-instruct',
    [ValidateSet('base.en','small.en','base','small')][string]$Whisper = 'small.en'
)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root 'backend\.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) { throw 'Create the backend .venv first (Python 3.12 recommended).' }
$ollama = (Get-Command ollama.exe -ErrorAction SilentlyContinue).Source
if (-not $ollama) { $ollama = Join-Path $env:LOCALAPPDATA 'Programs\Ollama\ollama.exe' }
if (-not (Test-Path -LiteralPath $ollama)) { throw 'Install Ollama for Windows from https://ollama.com/download/windows, launch it, and rerun.' }
& $ollama pull $Model
if ($LASTEXITCODE -ne 0) { throw 'Ollama model download failed. Ensure Ollama is running.' }
Push-Location (Join-Path $root 'backend')
try {
    & $python -m pip install -e '.[desktop,uia,voice]'
    if ($LASTEXITCODE -ne 0) { throw 'Backend installation failed.' }
    $destination = Join-Path $env:LOCALAPPDATA "AeroDesk\models\faster-whisper-$Whisper"
    & $python -c 'import sys; from huggingface_hub import snapshot_download; snapshot_download(repo_id="Systran/faster-whisper-"+sys.argv[1], local_dir=sys.argv[2])' $Whisper $destination
    if ($LASTEXITCODE -ne 0) { throw 'Whisper model download failed.' }
} finally { Pop-Location }
Write-Host 'Local models downloaded. Start with scripts\start-local.ps1 (same -Model and -Whisper options).'
