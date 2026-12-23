# AeroDesk

AeroDesk is an independent Windows-first AI desktop assistant project. Phase 1 builds an original, local desktop-control foundation before adding vision, LangGraph, LangSmith, voice and a desktop interface.

## Voice-first desktop assistant (0.3.0)

The compact voice-first assistant discovers installed applications, observes the active window, and performs general multi-app tasks. Start listening once, speak naturally and approve consequential actions by voice. See [Voice assistant setup, scope and limitations](docs/voice-assistant.md).

For entirely local inference, install Ollama for Windows, then use `scripts/setup-local.ps1` followed by `scripts/start-local.ps1` to download and run Qwen3-VL and faster-whisper. The floating microphone dock stays visible while tasks run; Gemini is optional.

## Windows desktop beta (0.2.0)

The develop branch now contains a Windows-first Electron + React desktop beta, FastAPI loopback backend, model-assisted guide and agent modes, local commands, optional speech transcription and LangGraph orchestration. Start with local commands; model access and selected-window screenshot/control sharing are opt-in.

See [Desktop setup and test guide](docs/desktop-beta.md) for launch, API setup, model configuration, voice, evaluations and installer packaging. The existing CLI remains available for development.

## Phase 1: Desktop automation foundation

- Discover visible windows, their HWND/PID and absolute screen rectangles.
- Inspect UI Automation control names, types and bounds (optional dependency).
- Capture an explicitly selected foreground window into a local PNG.
- Preview allowlisted app launches, coordinate clicks, printable text entry and navigation keys.
- Require interactive confirmation for live input; recheck window identity, focus and click hit-testing.
- Support cooperative cancellation, no concurrent input commands, and a platform driver boundary.

The original Phase 1 CLI needs no API keys, external services or network listeners. The separate desktop beta is documented above.

## Setup (Windows, PowerShell)

Python 3.12 or newer is required. Python 3.12 is recommended for optional UI Automation dependencies.

    git clone -b develop https://github.com/bhargavagottam/AeroDesk.git
    cd AeroDesk/backend
    py -3.12 -m venv .venv
    .\.venv\Scripts\python.exe -m pip install -e .
    .\.venv\Scripts\python.exe -m pip install -e ".[uia]"

If you have another compatible Python version, replace py -3.12 with its launcher command. No activation or PowerShell execution-policy changes are necessary.

## Try the tools manually

Use a disposable Notepad window with no important content. Never run tests against personal accounts or privileged applications.

    .\.venv\Scripts\python.exe -m aerodesk --help
    .\.venv\Scripts\python.exe -m aerodesk launch notepad
    .\.venv\Scripts\python.exe -m aerodesk launch notepad --execute
    .\.venv\Scripts\python.exe -m aerodesk windows

The first launch command only previews. The second requires typing YES. The windows command prints local JSON; note the Notepad handle and process ID. Substitute those actual IDs for 12345 and 6789 below.

    .\.venv\Scripts\python.exe -m aerodesk inspect --hwnd 12345 --pid 6789
    .\.venv\Scripts\python.exe -m aerodesk type --hwnd 12345 --pid 6789 --text "Hello from AeroDesk"
    .\.venv\Scripts\python.exe -m aerodesk type --hwnd 12345 --pid 6789 --text "Hello from AeroDesk" --execute
    .\.venv\Scripts\python.exe -m aerodesk key --hwnd 12345 --pid 6789 enter --execute
    New-Item -ItemType Directory -Force captures
    .\.venv\Scripts\python.exe -m aerodesk capture --hwnd 12345 --pid 6789 --out captures/capture.png

For a click, use an absolute screen coordinate inside the selected window, obtained from its UI Automation control bounds:

    .\.venv\Scripts\python.exe -m aerodesk click --hwnd 12345 --pid 6789 --x 200 --y 300

Add --execute only when ready to confirm. The CLI will attempt to focus the chosen window, and fail if Windows refuses. Capture also asks for confirmation and never overwrites a file. Do not type credentials or tokens as command-line arguments. Screen capture crops the visible desktop bounds: overlapping windows and overlays may appear in the image. Keep only the test window visible.

## Tests (no desktop actions)

    cd backend
    .\.venv\Scripts\python.exe -m unittest discover -s tests -v

The unit suite uses a fake driver: no clicks, typing, app launches or screenshots. Live Windows integration requires a disposable app/window; mixed-DPI monitors, elevated windows, timing races and some custom UI controls can fail. The focus and hit-test checks reduce risk but are not a security sandbox. Ctrl+C stops the CLI cooperatively; already executed input cannot be undone. A future desktop shell will add a global emergency stop.

## Architecture and next milestone

See [Phase 1 design](docs/phase1.md) and [Desktop beta guide](docs/desktop-beta.md). The beta implements model-assisted steps and local task event streaming; full continuous audiovisual collaboration, long-running workflow persistence and macOS/Linux native drivers remain future work.

AeroDesk is not derived from another desktop agent project. See LICENSE for this repository's license.
