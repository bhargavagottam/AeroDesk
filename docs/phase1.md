# Phase 1 engineering notes

## Boundaries

CLI -> validated models -> DesktopSession -> DesktopDriver protocol -> WindowsDriver.

- models.py: Pydantic contracts mirror the role of runtime validation in a TypeScript frontend. Window identity is an HWND/PID pair; clicks use absolute virtual-desktop coordinates.
- controller.py: platform-neutral execution, approval, target revalidation, cooperative cancellation and serial execution. This layer will eventually be invoked by a controlled agent tool adapter.
- windows.py: original Win32 implementation (enumeration, input, focus, hit testing); Pillow local screenshot and optional UI Automation inspection.
- cli.py: explicitly invoked commands; preview by default, with interactive confirmation before any live input.

## Acceptance tests

1. List visible windows and inspect a disposable Notepad window.
2. Preview Notepad launch and click/type/key without side effects.
3. Explicitly approve launch and demonstrate typing into the selected Notepad window.
4. Reject an out-of-bounds click and stale target.
5. Deny input, cancel, and ensure no new action occurs.
6. Capture the test window to a new PNG and reject overwrite.
7. Run isolated unit tests (no real computer input).

## Known constraints

The first release does not execute arbitrary shells, unrestricted app launch, hotkeys, drag, scrolling, multi-step workflows or autonomous actions. It does not bypass elevation/UIPI. UIA is optional and metadata-only; protected or inaccessible windows may refuse access. Captures are visible desktop crops, not isolated compositor surfaces. Screenshots are not persisted unless explicitly requested. Focus checks are best effort and cannot prevent every race or dangerous action inside a confirmed target. Use a disposable window. A global stop and user activity takeover are future requirements, not guarantees of this CLI.

## Phase 2 contract

A local observation provider will produce a structured description and optional screenshot. A vision model will propose one typed action. The policy layer will validate the selected window and route any proposed action to preview/approval; it will never let model output bypass the controller. Verification must observe the actual outcome, not merely assume that input events succeeded. Model access, screenshots and tracing will be explicitly opt-in; LangSmith traces must redact inputs and not store screen images by default.
