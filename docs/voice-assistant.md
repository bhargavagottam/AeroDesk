# AeroDesk 0.3 — voice-first general desktop assistant

AeroDesk is independent and uses a general vision-and-action agent, rather than hardcoded task workflows. It discovers installed Start menu applications and open windows, sees the active window, chooses a next step, verifies the result through another observation, and can switch programs as needed.

## Run

Pull develop, keep the existing backend virtual environment and Gemini configuration. From apps/desktop, npm install then npm start. If Python dependencies are missing use backend's .venv/scripts/python.exe -m pip install -e ".[desktop,uia]". Gemini is recognized by its configured OpenAI-compatible Google endpoint. A local Whisper model remains optional; if none is configured and Gemini is the provider, the same configured Gemini API handles transcription. Audio is segmented locally into utterances; this is turn-based, not continuous Gemini Live streaming.

Click the large microphone once to start. The panel is compact and hides during task execution to avoid obstructing the target window. Say an instruction naturally. No window selection, text box or per-step Continue button is required. The task loops automatically, with a maximum of 24 steps and five minutes. If an action needs confirmation, AeroDesk speaks the proposal and shows the compact review. Say "allow", "stop", or "deny". Say "stop listening" to shut off the microphone and stop any active task. Ctrl+Alt+Esc cancels independently of speech transcription, and Ctrl+Alt+Space summons/hides the panel. Voice stop is subject to transcription latency; user input already sent to an app cannot be undone.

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
