"""Optional, strictly local transcription using a pre-downloaded Whisper model."""
import os
import wave
from io import BytesIO
from pathlib import Path
from threading import Lock
from .controller import DesktopError

_lock = Lock()
_model = None


def decode_wav(audio: bytes):
    """Decode the recorder's 16-bit mono WAV in memory, without PyAV."""
    import numpy as np
    try:
        with wave.open(BytesIO(audio), "rb") as wav:
            rate, count = wav.getframerate(), wav.getnframes()
            if (wav.getnchannels() != 1 or wav.getsampwidth() != 2 or
                    wav.getcomptype() != "NONE" or not 8000 <= rate <= 96000 or
                    count == 0 or count / rate > 22):
                raise ValueError("Unsupported microphone format")
            raw = wav.readframes(count)
        if len(raw) != count * 2:
            raise ValueError("Truncated recording")
        samples = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
        if rate != 16000:
            positions = np.arange(round(count * 16000 / rate), dtype=np.float64) * (rate / 16000)
            samples = np.interp(positions, np.arange(count), samples).astype(np.float32)
        return samples
    except (wave.Error, EOFError, ValueError):
        raise DesktopError("Invalid microphone recording. Expected a 16-bit mono WAV.") from None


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
            samples = decode_wav(audio)
            if _model is None:
                _model = WhisperModel(str(model_path), device="cpu", compute_type="int8", local_files_only=True)
            # Passing 16 kHz float32 samples skips Faster Whisper's file decoder.
            segments, _ = _model.transcribe(samples, vad_filter=True, beam_size=1, condition_on_previous_text=False)
            text = " ".join(s.text.strip() for s in segments).strip()
            return text[:2000]
        except ImportError:
            raise DesktopError("Install the voice extra: pip install -e '.[voice]'") from None
        except DesktopError:
            raise
        except Exception as exc:
            raise DesktopError(f"Local speech recognition failed ({type(exc).__name__}). Check the downloaded Whisper model and local dependencies.") from None
