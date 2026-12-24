import difflib
from dataclasses import asdict, dataclass, field

import numpy as np

from .acoustic import FRAME_SECONDS
from .align import AlignmentError, ctc_viterbi, greedy_decode
from .gurmukhi import normalize
from .pronounce import explain, pronounce_line

GOOD = 60
CLEAR = 80
UNCLEAR = 40
WRITTEN_FORM_MARGIN = 0.5
MISSED_HEARD_RATIO = 0.5
ON_LINE_COVERAGE = 0.45
PARTIAL_COVERAGE = 0.25
PARTIAL_PRECISION = 0.65
START_COVERAGE = 0.55
START_MIN_SOUNDS = 6
LITTLE_HEARD = 0.35
SPEECH_RMS = 0.01
CUT_RATIO = 0.5
CUT_WINDOW = 0.6
QUIET_LEVEL = 0.2
PAUSED = 0.15
WRONG_PAUSE = 0.4


@dataclass
class WordResult:
    index: int
    text: str
    spoken: str
    score: int
    status: str
    start: float
    end: float
    heard: str
    issue: str = None
    tip: str = None


@dataclass
class Pause:
    word: int
    type: str
    seconds: float
    paused: bool


@dataclass
class LineResult:
    score: int
    words: list
    heard: str
    duration: float
    coverage: float = 1.0
    off_target: bool = False
    partial: bool = False
    too_little: bool = False
    cut_off: bool = False
    pauses: list = field(default_factory=list)

    def to_dict(self):
        return asdict(self)


SAME_SOUND = ["ੰਂ", "ਇਈਏ", "ਉਊਓ", "ਿੀ", "ੁੂ"]
UNSCORED = "ੱ"
NASALS = "ੰਂ"
NASAL_SOUNDS = "ੰਨਣਮ"
DOUBLES_NEXT = "ਨਮਣਙਞ"
NASAL_MARGIN = 3.0
TONAL = {"ਭ": "ਪਬ"}
SOFT_FINAL = "ਹ"
EITHER_READING = frozenset(normalize(w) for w in ("ਹੋਹਿ", "ਪੋਹਿ"))


class SoundMap:
    def __init__(self, model):
        self.canonical = {}
        self.groups = []
        for group in SAME_SOUND:
            ids = [model.vocab[c] for c in group if c in model.vocab]
            if ids:
                self.groups.append(ids)
                for i in ids:
                    self.canonical[i] = ids[0]
        self.tonal = [(model.vocab[k], [model.vocab[c] for c in v if c in model.vocab])
                      for k, v in TONAL.items() if k in model.vocab]
        self.silent = [model.vocab[c] for c in UNSCORED if c in model.vocab]
        if model.word_sep is not None:
            self.silent.append(model.word_sep)

    def merge(self, log_probs, blank):
        lp = log_probs.copy()
        for ids in self.groups:
            if len(ids) > 1:
                lp[:, ids[0]] = np.logaddexp.reduce(log_probs[:, ids], axis=1)
                lp[:, ids[1:]] = -np.inf
        if self.silent:
            lp[:, blank] = np.logaddexp.reduce(log_probs[:, [blank, *self.silent]], axis=1)
            lp[:, self.silent] = -np.inf
        return lp

    def accepted(self, tokens):
        tokens = set(tokens)
        return tokens.union(*(alts for k, alts in self.tonal if k in tokens))

    def with_tones(self, log_probs):
        lp = log_probs.copy()
        for k, alts in self.tonal:
            if alts:
                lp[:, k] = np.logaddexp.reduce(log_probs[:, [k, *alts]], axis=1)
        return lp


_sound_maps = {}


def sound_map(model):
    if id(model) not in _sound_maps:
        _sound_maps[id(model)] = SoundMap(model)
    return _sound_maps[id(model)]


def encode(text, model):
    sounds = sound_map(model)
    ids = []
    for ch in normalize(text):
        i = model.vocab.get(ch)
        if i is None or i in sounds.silent:
            continue
        ids.append(sounds.canonical.get(i, i))
    return ids


def _gurmukhi(ch):
    return "਀" <= ch <= "੿"


def decode(ids, model):
    chars = (" " if i == model.word_sep else model.id_to_char.get(i, "") for i in ids)
    return " ".join("".join(c for c in chars if c == " " or _gurmukhi(c)).split())


def _gop(tone_lp, log_probs, frames, token):
    return float(np.mean(np.minimum(tone_lp[frames, token] - log_probs[frames].max(axis=1), 0)))


def _last_consonant(ids, model):
    chars = [model.id_to_char.get(int(i), "") for i in ids]
    return next((c for c in reversed(chars) if "\u0a15" <= c <= "\u0a39" or "\u0a59" <= c <= "\u0a5e"), None)


def _soft_final_unheard(word, targets, heard_ids, model):
    return (word.spoken.endswith(SOFT_FINAL) and len(targets) > 1 and len(heard_ids) > 0
            and _last_consonant(heard_ids, model) == _last_consonant(targets[:-1], model))


def _plan(words, model):
    targets, owner = [], []
    for i, w in enumerate(words):
        ids = encode(w.spoken, model)
        targets.extend(ids)
        owner.extend([i] * len(ids))
    return targets, owner


def _prefers_written(word, log_probs, region, model):
    written = encode(word.text, model)
    spoken = encode(word.spoken, model)
    if not written or written == spoken or region.stop - region.start < len(written):
        return False
    lp = log_probs[region]
    try:
        _, ll_written = ctc_viterbi(lp, written, model.blank)
        _, ll_spoken = ctc_viterbi(lp, spoken, model.blank)
    except AlignmentError:
        return False
    return ll_written - ll_spoken > WRITTEN_FORM_MARGIN


def _written_score(word, tone_lp, log_probs, region, model):
    written = encode(word.text, model)
    frame_token, _ = ctc_viterbi(tone_lp[region], written, model.blank)
    return int(round(np.mean([
        100 * np.exp(_gop(tone_lp[region], log_probs[region], np.flatnonzero(frame_token == k), token))
        for k, token in enumerate(written)
    ])))


def _nasal_marks(spoken):
    return [i for i, c in enumerate(spoken) if c in NASALS and (spoken[i + 1:i + 2] or " ") not in DOUBLES_NEXT]


def _drops_nasal(word, log_probs, region, model):
    marks = _nasal_marks(word.spoken)
    if not marks:
        return False
    dropped = encode("".join(c for i, c in enumerate(word.spoken) if i not in marks), model)
    if region.stop - region.start < len(dropped) + len(marks):
        return False
    lp = log_probs[region]
    try:
        _, ll_dropped = ctc_viterbi(lp, dropped, model.blank)
        ll_nasal = max(
            ctc_viterbi(lp, encode("".join(sound if i in marks else c for i, c in enumerate(word.spoken)), model), model.blank)[1]
            for sound in NASAL_SOUNDS
        )
    except AlignmentError:
        return False
    return ll_dropped - ll_nasal > NASAL_MARGIN


def _tip(word, status, issue, heard, score=None):
    if status == "correct" and score is not None and score < CLEAR:
        if heard and heard != word.spoken:
            return f"Almost right. We heard '{heard}' instead of '{word.spoken}'."
        return f"Almost right. Say '{word.spoken}' a little more clearly."
    if issue == "nasal":
        return (f"Say the nasal sound in '{word.spoken}'. The tippi (ੰ) or bindi (ਂ) adds an 'n' sound "
                "through the nose; we heard the word without it.")
    if issue:
        return f"Read '{word.spoken}', not '{word.text}'. {word.note or explain(issue)}"
    if status == "missed":
        return f"'{word.spoken}' was skipped."
    if status == "wrong":
        return f"Expected '{word.spoken}', heard '{heard or '…'}'."
    if status == "unclear":
        return f"Say '{word.spoken}' more clearly."
    return None


def _heard_ids(log_probs, model):
    return [t for t in greedy_decode(log_probs, model.blank) if _gurmukhi(model.id_to_char.get(t, ""))]


def overlap(expected, heard):
    if not expected:
        return 1.0, 1.0
    blocks = difflib.SequenceMatcher(None, expected, heard, autojunk=False).get_matching_blocks()
    matched = sum(b.size for b in blocks)
    return matched / len(expected), matched / len(heard) if heard else 0.0


def _starts_line(words, model, heard):
    for k in range(1, len(words) + 1):
        prefix, _ = _plan(words[:k], model)
        if len(prefix) < START_MIN_SOUNDS:
            continue
        cov, prec = overlap(prefix, heard)
        if cov >= START_COVERAGE and prec >= PARTIAL_PRECISION:
            return True
    return False


def _said_prefix(words, model, heard, matched_full):
    for k in range(1, len(words) + 1):
        prefix, _ = _plan(words[:k], model)
        if overlap(prefix, heard)[0] * len(prefix) >= 0.9 * matched_full:
            return k
    return len(words)


def ends_mid_speech(audio, sample_rate=16000):
    win = sample_rate // 10
    n = len(audio) // win
    if n < 5:
        return False
    rms = np.sqrt(np.mean(np.asarray(audio[: n * win], dtype=np.float64).reshape(n, win) ** 2, axis=1))
    speech = np.percentile(rms, 75)
    return speech > SPEECH_RMS and rms[-1] > CUT_RATIO * speech


def score_log_probs(raw_log_probs, words, model, cut_off=False):
    log_probs = sound_map(model).merge(raw_log_probs, model.blank)
    T = log_probs.shape[0]
    targets, owner = _plan(words, model)
    heard_all = _heard_ids(log_probs, model)
    line_coverage, precision = overlap(targets, heard_all)
    partial = off_target = False
    if line_coverage < ON_LINE_COVERAGE:
        partial = (line_coverage >= PARTIAL_COVERAGE and precision >= PARTIAL_PRECISION) or _starts_line(words, model, heard_all)
        off_target = not partial
    too_little = off_target and len(heard_all) < LITTLE_HEARD * len(targets)

    said = len(words)
    if partial:
        said = _said_prefix(words, model, heard_all, line_coverage * len(targets))
    elif off_target:
        said = 0
    if said < len(words):
        targets, owner = _plan(words[:said], model)
    tone_lp = sound_map(model).with_tones(log_probs)
    frame_token, _ = ctc_viterbi(tone_lp, targets, model.blank)

    token_frames = [np.flatnonzero(frame_token == k) for k in range(len(targets))]
    owner = np.array(owner)
    results = []
    for i, w in enumerate(words):
        if i >= said and encode(w.spoken, model):
            end_s = round(T * FRAME_SECONDS, 2)
            results.append(WordResult(i, w.text, w.spoken, 0, "missed", end_s, end_s, "", None, _tip(w, "missed", None, "")))
            continue
        toks = np.flatnonzero(owner == i)
        if len(toks) == 0:
            results.append(WordResult(i, w.text, w.spoken, None, "unchecked", 0.0, 0.0, ""))
            continue
        first, last = token_frames[toks[0]], token_frames[toks[-1]]
        start, end = int(first[0]), int(last[-1]) + 1
        sounds = [100 * np.exp(_gop(tone_lp, log_probs, token_frames[k], targets[k])) for k in toks]
        score = int(round(np.mean(sounds)))

        before = toks[0] - 1
        after = toks[-1] + 1
        region = slice(
            int(token_frames[before][-1]) + 1 if before >= 0 else 0,
            int(token_frames[after][0]) if after < len(targets) else T,
        )
        heard_ids = _heard_ids(log_probs[region], model)
        if heard_ids and before >= 0 and heard_ids[0] == targets[before] != targets[toks[0]]:
            heard_ids = heard_ids[1:]
        if heard_ids and after < len(targets) and heard_ids[-1] == targets[after] != targets[toks[-1]]:
            heard_ids = heard_ids[:-1]
        heard = decode(heard_ids, model)
        if _soft_final_unheard(w, [targets[k] for k in toks], heard_ids, model):
            score = max(score, int(round(np.mean(sounds[:-1]))))

        issue = None
        read_as_written = _prefers_written(w, log_probs, region, model)
        if read_as_written and w.text in EITHER_READING:
            score = max(score, _written_score(w, tone_lp, log_probs, region, model))
            read_as_written = False
        if score < UNCLEAR and len(heard_ids) < len(toks) * MISSED_HEARD_RATIO:
            status = "missed"
        elif read_as_written:
            status, issue = "wrong", w.rules[0]
            score = min(score, UNCLEAR - 1)
        elif score >= UNCLEAR and _drops_nasal(w, log_probs, region, model):
            status, issue = "wrong", "nasal"
            score = min(score, UNCLEAR - 1)
        elif score >= GOOD:
            status = "correct"
        elif score >= UNCLEAR:
            status = "unclear"
        else:
            status = "wrong"
        if status in ("correct", "unclear") and not sound_map(model).accepted(targets[k] for k in toks).intersection(heard_ids):
            status = "wrong" if heard_ids else "missed"
            score = min(score, UNCLEAR - 1)
        results.append(WordResult(
            i, w.text, w.spoken, score, status,
            round(start * FRAME_SECONDS, 2), round(end * FRAME_SECONDS, 2),
            heard, issue, _tip(w, status, issue, heard, score),
        ))

    if off_target:
        for r in results:
            if r.score is not None:
                r.score, r.status, r.issue, r.tip = 0, "missed", None, None
    elif partial:
        for r in results[said:]:
            if r.score is not None:
                r.tip = f"You stopped before '{r.spoken}'. Recite the whole line."
    cut = False
    if cut_off and not off_target:
        duration = T * FRAME_SECONDS
        for r in reversed(results):
            if r.index >= said or (r.score is None and r.status == "unchecked"):
                continue
            if r.status == "correct" or r.end < duration - CUT_WINDOW:
                break
            r.score, r.status, r.issue = None, "cut", None
            r.tip = "The recording stopped before this word was finished. Tap the button a moment after the last word."
            cut = True
    scored = [r.score for r in results if r.score is not None]
    return LineResult(
        score=int(round(np.mean(scored))) if scored else 0,
        words=results,
        heard=decode(greedy_decode(raw_log_probs, model.blank), model),
        duration=round(T * FRAME_SECONDS, 2),
        coverage=round(line_coverage, 2),
        off_target=off_target,
        partial=partial,
        too_little=too_little,
        cut_off=cut,
    )


def _longest(flags):
    best = run = 0
    for f in flags:
        run = run + 1 if f else 0
        best = max(best, run)
    return best


def pauses(audio, words, visraam, sample_rate=16000):
    hop = int(FRAME_SECONDS * sample_rate)
    n = len(audio) // hop
    if n == 0:
        return []
    rms = np.sqrt((audio[:n * hop].reshape(n, hop) ** 2).mean(axis=1))
    quiet = rms < QUIET_LEVEL * np.percentile(rms, 90)
    marks = dict(visraam)
    found = []
    for a, b in zip(words, words[1:]):
        if a.score is None or b.score is None or "missed" in (a.status, b.status):
            continue
        seconds = round(_longest(quiet[int(a.end / FRAME_SECONDS):int(b.start / FRAME_SECONDS)]) * FRAME_SECONDS, 2)
        if a.index in marks:
            found.append(Pause(a.index, marks[a.index], seconds, seconds >= PAUSED))
        elif seconds >= WRONG_PAUSE:
            found.append(Pause(a.index, None, seconds, True))
    return found


class Scorer:
    def __init__(self, model=None):
        if model is None:
            from .acoustic import AcousticModel
            model = AcousticModel()
        self.model = model

    def score(self, audio, line):
        words = pronounce_line(line) if isinstance(line, str) else list(line.words)
        result = score_log_probs(self.model.log_probs(audio), words, self.model, cut_off=ends_mid_speech(audio))
        if not result.off_target:
            result.pauses = pauses(audio, result.words, getattr(line, "visraam", ()))
        return result
