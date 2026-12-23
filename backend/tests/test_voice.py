import io
import unittest
import wave

from aerodesk.controller import DesktopError
from aerodesk.voice import decode_wav

try:
    import numpy as np
except ImportError:
    np = None


def recording(rate, channels=1):
    buffer = io.BytesIO()
    with wave.open(buffer, 'wb') as wav:
        wav.setnchannels(channels)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        wav.writeframes(b'\0\0' * rate * channels)
    return buffer.getvalue()


@unittest.skipIf(np is None, 'Optional local voice dependencies not installed')
class VoiceTests(unittest.TestCase):
    def test_48khz_wav_resamples_to_16khz(self):
        samples = decode_wav(recording(48000))
        self.assertEqual(samples.dtype, np.float32)
        self.assertEqual(samples.shape, (16000,))
        self.assertTrue(np.all(samples == 0))

    def test_native_16khz_wav(self):
        self.assertEqual(len(decode_wav(recording(16000))), 16000)

    def test_invalid_or_stereo_audio_rejected(self):
        for data in (b'not a wav', recording(16000, 2), recording(16000)[:-2]):
            with self.assertRaises(DesktopError):
                decode_wav(data)
