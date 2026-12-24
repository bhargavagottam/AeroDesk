# AeroDesk 0.3 — voice-first general desktop assistant

AeroDesk is independent and uses a general vision-and-action agent, rather than hardcoded task workflows. It discovers installed Start menu applications and open windows, sees the active window, chooses a next step, verifies the result through another observation, and can switch programs as needed.

## Local-first mode (recommended for private desktop use)

Use Ollama for visual reasoning and faster-whisper for speech. These are independent of Gemini and no API key is required. Install and open [Ollama for Windows](https://ollama.com/download/windows), then from the repository root:

```powershell
git pull origin develop
powershell -ExecutionPolicy Bypass -File .\scripts\setup-local.ps1
powershell -ExecutionPolicy Bypass -File .\scripts\start-local.ps1
```

Install 64-bit Python 3.12 first (`winget install -e --id Python.Python.3.12`), then open a fresh PowerShell and verify `py -3.12 --version`. The setup script creates a dedicated `backend/.venv-local` on Python 3.12, leaving your existing `.venv` untouched. This avoids native dependency incompatibilities (for example, an unavailable ONNX Runtime wheel on a newer Python release). It downloads `qwen3-vl:4b-instruct` and Whisper `small.en` once and installs the local backend dependencies. The start script verifies the local model is installed and launches Electron using the new environment. Use `-Model qwen3-vl:8b-instruct` on both scripts for a larger vision model, or `-Whisper base.en` for faster English transcription. For multilingual voice use `-Whisper small`. The model files stay on the computer; downloads require connectivity. Local speed depends on hardware, other applications and task complexity. Start with 4B and measure before moving up. The local model is called using Ollama's native structured-output API, with a bounded context and image size, and kept loaded for 10 minutes after a request. Simple exact installed-app launches need no model; multi-step tasks use the same general agent. `Launch requested` is not proof that a window opened.

## Cloud fallback

Pull develop, keep the existing backend virtual environment and Gemini configuration. From apps/desktop, npm install then npm start. If Python dependencies are missing use backend's .venv/scripts/python.exe -m pip install -e ".[desktop,uia]". Gemini is recognized by the configured Google endpoint (or provider `gemini`) and general assistant requests use Google's native content-generation API. Errors report the HTTP status or malformed output without exposing the provider response or credentials. A local Whisper model remains optional; if none is configured and Gemini is the provider, the same configured Gemini API handles transcription. Audio is segmented locally into utterances; this is turn-based, not continuous streaming.

Click the microphone once to start. AeroDesk stays in a small, non-maximizable, always-on-top dock at the bottom center of the screen. Use the ellipsis only to see details or settings. Say an instruction naturally when ready. While a task is active, say “AeroDesk, [new instruction]” to replace it without repeating the instruction; other ambient speech is ignored. No window selection or text box is required. The task loops automatically, with a maximum of 24 steps and five minutes. If an action needs confirmation, AeroDesk speaks the proposal and shows the approval status. Say "allow", "stop", or "deny". Say "stop listening" to shut off the microphone and stop any active task. Ctrl+Alt+Esc cancels independently of speech transcription, and Ctrl+Alt+Space summons/hides the panel. Voice stop is subject to transcription latency; user input already sent to an app cannot be undone. The dock is visible during work and may obscure a small part of the underlying window; target hit-testing remains enabled. The microphone pauses during spoken feedback to limit echo, and does not automatically listen at startup.

Examples (not templates):
- Open Chrome, search for running shoes, and tell me what you find.
- Open Windows Settings and find Windows Update.
- Open an installed notes editor and type a meeting agenda.
- Find the search box in the application I'm using.

App launch uses the Windows-installed application catalog. Focus, browser navigation, scrolling and safe recognized navigation controls can run without repeated confirmation. Uncertain coordinate clicks, text entry, Enter, or consequential actions require approval. No arbitrary shell execution, admin privileges, or credential entry. Use disposable windows and remain present. Browser navigation works for supported native browsers. A request can fail if an application is not installed, accessibility metadata is absent, focus changes or an app is slow. The agent can report completion incorrectly; inspect its result and do not use for sensitive actions.

## Privacy

Clicking the microphone opts in to capturing spoken utterances and sending active-window screenshots, visible accessibility control metadata, app/window names, and the request to the configured model as needed. Selected-window crops can include overlap. Avoid banking, credentials, personal messaging and private windows; stop listening when discussing unrelated matters. No key is committed or shown in the UI. Do not paste API tokens into source files or chat. Local transcription is preferred if configured. Voice samples are kept in memory for cloud transcription and are not saved by the app; the provider's own retention and billing terms apply. LangSmith receives optional categorical metrics only.

## Tests

python -m unittest discover -s tests -v from backend verifies the mock desktop and general agent control flow, without real Windows input. End-to-end microphone capture, model grounding, native app activation, API billing and desktop packaging must be tested on a Windows PC with the provider configured.

Local speech now decodes microphone PCM WAV directly into 16 kHz samples, avoiding file-decoder incompatibilities. The local agent prefers indexed accessibility controls when available, requests vision when needed, and enforces per-action JSON fields before dispatching input. CPU-based image inference can still be much slower than text planning. If a request needs attention, the dock opens its compact details automatically.

Routine app launches use built-in entries, registered Windows App Paths, and Start menu shortcuts without waiting on a PowerShell process. Store-app catalog discovery refreshes asynchronously. AeroDesk verifies a matching foreground window before reporting a native app launch as complete. Duplicate transcripts no longer cancel the active task. To deliberately interrupt a running task with a new instruction, say “AeroDesk, [new instruction]” or “Instead, [new instruction]”; ordinary speech during a running task is ignored, and “stop” still cancels immediately after recognition.
