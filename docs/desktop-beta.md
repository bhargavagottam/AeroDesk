# AeroDesk 0.2 Windows desktop beta

AeroDesk is independent. The application stays on the develop branch until tested.

## 1. Install and start

Use Windows 10/11 x64, Git, Node.js 24 LTS, and Python 3.12 x64 (recommended for native dependencies). If already cloned, pull develop. Run from the repository root:

    git checkout develop
    git pull origin develop
    cd backend
    py -3.12 -m venv .venv
    .\.venv\Scripts\python.exe -m pip install -e ".[desktop,uia]"
    .\.venv\Scripts\python.exe -m unittest discover -s tests -v
    .\.venv\Scripts\python.exe evaluations/run.py
    cd ..\apps\desktop
    npm install
    npm start

If using an existing compatible virtualenv, skip its creation. The first npm install downloads Electron. The desktop launcher starts a Python child process bound only to loopback with a random session token and port. Closing AeroDesk stops the child.

## 2. Test offline first

- Select Agent mode, type "open notepad", click Start task, inspect the proposal and click Allow once.
- Refresh windows and select the disposable Notepad instance. Try "type Hello from AeroDesk", then allow. Check the actual text.
- Try "press enter" or "scroll down". They require another approval.
- Try Guide mode with "help". It never performs input.
- Use Ctrl+Alt+Space to show/hide the panel; Ctrl+Alt+Esc requests cancellation, including when the panel is hidden. Shortcut registration can conflict with another app; keep the panel Stop button available.
- Window identity, foreground, input geometry and mouse hit testing are checked. Windows may refuse activation or input. Keep the test window foreground and only use a disposable application. Do not grant administrator permissions to work around failures.

## 3. Configure a model (optional)

No model is needed for local commands. The provider is chosen via environment variables set in the same PowerShell terminal before npm start. Do not store credentials in Git, type them into the agent, or paste them into chat. A ChatGPT subscription does not automatically include API credits.

For OpenAI, use a vision-enabled Chat Completions model available to your API account:

    $env:AERODESK_PROVIDER = "openai"
    $env:AERODESK_MODEL = "<your vision model ID>"
    $env:OPENAI_API_KEY = "<your API key>"
    npm start

Remote providers receive the task text, window title/bounds, and only the screen/control data you explicitly opt in to share. OpenAI-compatible endpoints must use HTTPS. Set AERODESK_BASE_URL only when intentionally using a trusted compatible endpoint; its API key can be set as AERODESK_API_KEY.

For an already installed local Ollama-compatible vision model:

    $env:AERODESK_PROVIDER = "local"
    $env:AERODESK_BASE_URL = "http://127.0.0.1:11434/v1"
    $env:AERODESK_MODEL = "<installed vision model>"
    npm start

Local mode accepts loopback addresses only. There is no automatic remote fallback. For a model task, choose a disposable app and enable screenshot and/or control sharing. Screen capture is a visible desktop crop, not a private compositor surface; overlays can be captured. Model responses must be strict typed JSON. Invalid responses stop without executing. Choose Guide to receive a marker rather than input. Agent mode requires approval for every action, then Continue to re-observe. The model can only propose a bounded set of click, scroll, printable typing and single navigation key actions in the selected window. App launch is limited to exact local commands. Tasks are bounded to 8 actions and 5 minutes; cancellation is cooperative. Already dispatched inputs cannot be undone.

## 4. LangGraph and LangSmith

With the desktop extra installed, the observe/reason/validate path runs through LangGraph. The task coordinator handles approval, execution and subsequent observation; without LangGraph, the same deterministic pipeline remains available and the UI labels it as such. State is in-memory, no screenshot persistence.

    cd backend
    .\.venv\Scripts\python.exe evaluations/run.py

To opt in to LangSmith numeric/categorical metrics, set LANGSMITH_API_KEY, LANGSMITH_PROJECT and AERODESK_LANGSMITH_METRICS=1 before launching the desktop. Automatic graph tracing is disabled to avoid uploading raw state. The metric includes engine, action kind, status and duration only. Synthetic evaluation data can be uploaded explicitly:

    .\.venv\Scripts\python.exe evaluations/run.py --upload

This is a small deterministic routing evaluation, not a validated screen-grounding benchmark; test the real model separately.

## 5. Voice

Voice is push-to-talk with a 20-second cap. It does not auto-execute recognized speech. Install the extra from backend:

    .\.venv\Scripts\python.exe -m pip install -e ".[voice]"

Download a supported faster-whisper model directory separately, then set AERODESK_WHISPER_MODEL to that local directory before launching. Transcription uses local CPU inference and temporary files; no network fallback. Click Mic, stop, review/edit the transcript, then Start task. Read aloud uses an available local Windows speech voice. Real-time full-duplex audiovisual streaming is not included in this beta.

## 6. Build a Windows installer

From the repository root, after successful local tests:

    .\scripts\build-windows.ps1

Use -Voice to include the optional transcription runtime; model weights are not included. The script freezes the Python backend and builds an x64 NSIS installer in apps/desktop/release. The installer is unsigned until a release signing process is configured. Do not disable Windows security protections. A packaged build still requires model configuration in its launch environment.

## 7. Architecture and status

React renderer -> allowlisted Electron IPC -> authenticated loopback FastAPI HTTP/WebSocket -> TaskManager -> LangGraph observe/reason/validate -> typed proposal -> explicit revision-bound approval -> DesktopSession -> Windows driver. The provider never receives raw execution access. WebSocket events include status and approved-action preview, not screenshots, and polling is a fallback. The overlay is click-through and can be dismissed; markers use Windows physical-to-DIP conversion. Global emergency stop requests cooperative cancellation.

The beta is not yet a production Skydive-equivalent product. It does not implement continuous live streaming, cross-application autonomy, durable workflow storage, saved memory, automatic safety classification or native macOS/Linux drivers. Sensitive actions must not be delegated; per-action approval is not a security sandbox. Model accuracy, real Windows input, voice, overlays and the installer require end-to-end testing. Use disposable windows or a VM and do not test against personal accounts.
