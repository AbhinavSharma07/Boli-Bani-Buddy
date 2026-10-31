import numpy as np

DEFAULT_MODEL = "facebook/mms-1b-all"
DEFAULT_LANG = "pan"
SAMPLE_RATE = 16000
FRAME_SECONDS = 0.02
MIN_INPUT_RATE = 8000
MAX_INPUT_RATE = 192000


class AudioTooLong(ValueError):
    pass


def load_audio(path, sample_rate=SAMPLE_RATE, max_seconds=None):
    import soundfile as sf
    from scipy.signal import resample_poly

    info = sf.info(path)
    if not MIN_INPUT_RATE <= info.samplerate <= MAX_INPUT_RATE:
        raise ValueError(f"Unsupported sample rate {info.samplerate}")
    if max_seconds is not None and info.duration > max_seconds:
        raise AudioTooLong(f"{info.duration:.0f} seconds")
    if hasattr(path, "seek"):
        path.seek(0)
    audio, sr = sf.read(path, dtype="float32", always_2d=True)
    if not np.isfinite(audio).all():
        raise ValueError("Audio contains invalid samples")
    audio = audio.mean(axis=1)
    if sr != sample_rate:
        g = np.gcd(sr, sample_rate)
        audio = resample_poly(audio, sample_rate // g, sr // g).astype(np.float32)
    return audio


class AcousticModel:
    def __init__(self, model_id=DEFAULT_MODEL, lang=DEFAULT_LANG, device="cpu"):
        import torch
        from transformers import AutoProcessor, Wav2Vec2ForCTC

        kwargs = {"target_lang": lang, "ignore_mismatched_sizes": True} if lang else {}
        self.processor = AutoProcessor.from_pretrained(model_id, **({"target_lang": lang} if lang else {}))
        self.model = Wav2Vec2ForCTC.from_pretrained(model_id, **kwargs).to(device).eval()
        self.device = device
        self._torch = torch

        tok = self.processor.tokenizer
        self.vocab = tok.get_vocab()
        self.blank = tok.pad_token_id
        self.word_sep = self.vocab.get(tok.word_delimiter_token)
        self.id_to_char = {i: c for c, i in self.vocab.items()}

    def log_probs(self, audio):
        torch = self._torch
        inputs = self.processor(audio, sampling_rate=SAMPLE_RATE, return_tensors="pt")
        with torch.inference_mode():
            logits = self.model(inputs.input_values.to(self.device)).logits[0]
        return torch.log_softmax(logits.float(), dim=-1).cpu().numpy()
