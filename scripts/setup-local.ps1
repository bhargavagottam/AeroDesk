param(
    [ValidateSet('qwen3-vl:4b-instruct','qwen3-vl:8b-instruct','qwen3.5:4b','qwen3.5:9b')][string]$Model = 'qwen3-vl:4b-instruct',
    [ValidateSet('base.en','small.en','base','small')][string]$Whisper = 'small.en'
)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$venv = Join-Path $root 'backend\.venv-local'
$python = Join-Path $venv 'Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) {
    Write-Host 'Creating a dedicated Python 3.12 environment for local inference...'
    & py -3.12 -m venv $venv
    if ($LASTEXITCODE -ne 0) { throw 'Install Python 3.12 (64-bit) and rerun setup-local.ps1.' }
}
& $python -c 'import sys; sys.exit(0 if sys.version_info[:2] == (3,12) else 1)'
if ($LASTEXITCODE -ne 0) { throw 'The dedicated .venv-local must use Python 3.12. The original .venv is not changed.' }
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
