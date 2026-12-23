"""Optional, strictly local transcription using a pre-downloaded Whisper model."""
import os
import tempfile
from pathlib import Path
from threading import Lock
from .controller import DesktopError

_lock = Lock()
_model = None


def transcribe(audio: bytes) -> str:
    global _model
    if not audio or len(audio) > 8 * 1024 * 1024:
        raise DesktopError("Audio is empty or exceeds 8 MB.")
    model_path = Path(os.getenv("AERODESK_WHISPER_MODEL", ""))
    if not os.getenv("AERODESK_WHISPER_MODEL") or not model_path.is_dir():
        raise DesktopError("Set AERODESK_WHISPER_MODEL to a downloaded local faster-whisper model directory.")
    with _lock:
        try:
            from faster_whisper import WhisperModel
            if _model is None:
                _model = WhisperModel(str(model_path), device="cpu", compute_type="int8", local_files_only=True)
            # Use a local temporary file, removed when transcription completes.
            with tempfile.TemporaryDirectory(prefix="aerodesk-voice-") as directory:
                path = Path(directory) / ("recording.wav" if audio[:4] == b"RIFF" else "recording.webm")
                path.write_bytes(audio)
                segments, _ = _model.transcribe(str(path), vad_filter=True)
                text = " ".join(s.text.strip() for s in segments).strip()
            if not text:
                raise DesktopError("No speech detected.")
            return text[:2000]
        except ImportError:
            raise DesktopError("Install the voice extra: pip install -e '.[voice]'") from None
        except DesktopError:
            raise
        except Exception:
            raise DesktopError("Local transcription failed.") from None
