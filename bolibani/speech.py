import hashlib
import io
import os
import threading
from pathlib import Path

DEFAULT_TTS_MODEL = "facebook/mms-tts-pan"
CACHE_DIR = Path(__file__).resolve().parent.parent / "cache" / "tts"
RECORDED_DIR = Path(__file__).resolve().parent.parent / "recitation" / "clips"
NORMAL_RATE = 1.0
SLOW_RATE = 0.7
CLIP_PAD_BEFORE = 0.06
CLIP_PAD_AFTER = 0.1


def _to_wav(audio, sample_rate):
    import soundfile as sf

    buf = io.BytesIO()
    sf.write(buf, audio, sample_rate, format="WAV", subtype="PCM_16")
    return buf.getvalue()


def stretch(audio, rate, sample_rate, frame_seconds=0.04, search_seconds=0.01):
    import numpy as np

    frame = int(frame_seconds * sample_rate)
    hop = frame // 2
    tol = int(search_seconds * sample_rate)
    n_out = int(len(audio) / rate)
    padded = np.concatenate([audio, np.zeros(frame + 2 * tol, dtype=audio.dtype)])
    window = np.hanning(frame)
    out = np.zeros(n_out + frame)
    norm = np.zeros(n_out + frame)
    prev = 0
    for k, pos in enumerate(range(0, n_out, hop)):
        start = 0
        if k:
            lo = max(0, min(int(k * hop * rate), len(audio)) - tol)
            ref = padded[prev + hop:prev + hop + frame]
            start = lo + int(np.argmax(np.correlate(padded[lo:lo + 2 * tol + frame], ref, "valid")))
        out[pos:pos + frame] += padded[start:start + frame] * window
        norm[pos:pos + frame] += window
        prev = start
    return (out[:n_out] / np.maximum(norm[:n_out], 1e-3)).astype(np.float32)


class CachedVoice:
    model_id = None

    def __init__(self, cache_dir=CACHE_DIR):
        self.cache_dir = Path(cache_dir) if cache_dir else None
        self._lock = threading.Lock()

    def synthesize(self, text, rate):
        raise NotImplementedError

    def _key(self, text, rate):
        return hashlib.sha1(f"{self.model_id}|{rate}|{text}".encode()).hexdigest()

    def wav(self, text, rate=NORMAL_RATE):
        if not self.cache_dir:
            with self._lock:
                return self.synthesize(text, rate)
        path = self.cache_dir / f"{self._key(text, rate)}.wav"
        if path.exists():
            return path.read_bytes()
        with self._lock:
            if path.exists():
                return path.read_bytes()
            data = self.synthesize(text, rate)
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(f".{os.getpid()}.{threading.get_ident()}.tmp")
            tmp.write_bytes(data)
            os.replace(tmp, path)
        return data

    def clip(self, text, start, end, rate=NORMAL_RATE):
        import soundfile as sf

        audio, sr = sf.read(io.BytesIO(self.wav(text, rate)), dtype="float32")
        a = max(0, int((start - CLIP_PAD_BEFORE) * sr))
        b = min(len(audio), int((end + CLIP_PAD_AFTER) * sr))
        return _to_wav(audio[a:b], sr)


class MmsVoice(CachedVoice):
    def __init__(self, model_id=DEFAULT_TTS_MODEL, cache_dir=CACHE_DIR, device="cpu"):
        import torch
        from transformers import AutoTokenizer, VitsModel

        super().__init__(cache_dir)
        self._torch = torch
        self.model_id = model_id
        self.tokenizer = AutoTokenizer.from_pretrained(model_id)
        self.model = VitsModel.from_pretrained(model_id).to(device).eval()
        self.device = device

    def synthesize(self, text, rate=NORMAL_RATE):
        torch = self._torch
        torch.manual_seed(0)
        self.model.speaking_rate = rate
        inputs = self.tokenizer(text, return_tensors="pt").to(self.device)
        with torch.inference_mode():
            audio = self.model(**inputs).waveform[0].cpu().numpy()
        return _to_wav(audio, self.model.config.sampling_rate)


class GoogleVoice(CachedVoice):
    model_id = "google-translate-tts-pa"

    def synthesize(self, text, rate=NORMAL_RATE):
        import soundfile as sf
        from gtts import gTTS

        mp3 = io.BytesIO()
        gTTS(text, lang="pa", slow=rate < NORMAL_RATE).write_to_fp(mp3)
        audio, sr = sf.read(io.BytesIO(mp3.getvalue()), dtype="float32")
        return _to_wav(audio, sr)


class RecordedVoice(CachedVoice):
    model_id = "giani"

    def __init__(self, cache_dir=RECORDED_DIR):
        super().__init__(cache_dir)

    def _key(self, text, rate):
        return hashlib.sha1(text.encode()).hexdigest()

    def synthesize(self, text, rate=NORMAL_RATE):
        raise FileNotFoundError("No recording of this line")

    def _slowed(self, data, rate):
        import soundfile as sf

        if rate == NORMAL_RATE:
            return data
        audio, sr = sf.read(io.BytesIO(data), dtype="float32")
        return _to_wav(stretch(audio, rate, sr), sr)

    def wav(self, text, rate=NORMAL_RATE):
        return self._slowed(super().wav(text), rate)

    def clip(self, text, start, end, rate=NORMAL_RATE):
        return self._slowed(super().clip(text, start, end), rate)

    def save(self, text, audio, sample_rate):
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        (self.cache_dir / f"{self._key(text, NORMAL_RATE)}.wav").write_bytes(_to_wav(audio, sample_rate))


VOICES = {"giani": RecordedVoice, "google": GoogleVoice, "mms": MmsVoice}
