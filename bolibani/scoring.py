from dataclasses import asdict, dataclass

import numpy as np

from .acoustic import FRAME_SECONDS
from .align import AlignmentError, ctc_viterbi, greedy_decode
from .gurmukhi import normalize
from .pronounce import explain, pronounce_line

GOOD = 70
UNCLEAR = 40
WRITTEN_FORM_MARGIN = 2.0
MISSED_HEARD_RATIO = 0.5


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
class LineResult:
    score: int
    words: list
    heard: str
    duration: float

    def to_dict(self):
        return asdict(self)


def encode(text, model):
    ids = []
    for ch in normalize(text):
        if ch == " ":
            if model.word_sep is not None:
                ids.append(model.word_sep)
        elif ch in model.vocab:
            ids.append(model.vocab[ch])
    return ids


def decode(ids, model):
    return "".join(" " if i == model.word_sep else model.id_to_char.get(i, "") for i in ids).strip()


def _gop(log_probs, frames, token):
    lp = log_probs[frames]
    return float(np.mean(lp[:, token] - lp.max(axis=1)))


def _plan(words, model):
    targets, owner = [], []
    for i, w in enumerate(words):
        ids = [t for t in encode(w.spoken, model) if t != model.word_sep]
        targets.extend(ids)
        owner.extend([i] * len(ids))
    return targets, owner


def _merge_separator(log_probs, model):
    if model.word_sep is None:
        return log_probs
    lp = log_probs.copy()
    lp[:, model.blank] = np.logaddexp(lp[:, model.blank], lp[:, model.word_sep])
    lp[:, model.word_sep] = -np.inf
    return lp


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


def _tip(word, status, issue, heard):
    if issue:
        return f"Read '{word.spoken}', not '{word.text}'. {word.note or explain(issue)}"
    if status == "missed":
        return f"'{word.spoken}' was skipped."
    if status == "wrong":
        return f"Expected '{word.spoken}', heard '{heard or '…'}'."
    if status == "unclear":
        return f"Say '{word.spoken}' more clearly."
    return None


def score_log_probs(raw_log_probs, words, model):
    log_probs = _merge_separator(raw_log_probs, model)
    T = log_probs.shape[0]
    targets, owner = _plan(words, model)
    frame_token, _ = ctc_viterbi(log_probs, targets, model.blank)

    token_frames = [np.flatnonzero(frame_token == k) for k in range(len(targets))]
    owner = np.array(owner)
    results = []
    for i, w in enumerate(words):
        toks = np.flatnonzero(owner == i)
        if len(toks) == 0:
            results.append(WordResult(i, w.text, w.spoken, None, "unchecked", 0.0, 0.0, ""))
            continue
        first, last = token_frames[toks[0]], token_frames[toks[-1]]
        start, end = int(first[0]), int(last[-1]) + 1
        score = int(round(100 * np.exp(np.mean([_gop(log_probs, token_frames[k], targets[k]) for k in toks]))))

        before = toks[0] - 1
        after = toks[-1] + 1
        region = slice(
            int(token_frames[before][-1]) + 1 if before >= 0 else 0,
            int(token_frames[after][0]) if after < len(targets) else T,
        )
        heard_ids = greedy_decode(log_probs[region], model.blank)
        if heard_ids and before >= 0 and heard_ids[0] == targets[before] != targets[toks[0]]:
            heard_ids = heard_ids[1:]
        if heard_ids and after < len(targets) and heard_ids[-1] == targets[after] != targets[toks[-1]]:
            heard_ids = heard_ids[:-1]
        heard = decode(heard_ids, model)

        issue = None
        if score < UNCLEAR and len(heard_ids) < len(toks) * MISSED_HEARD_RATIO:
            status = "missed"
        elif _prefers_written(w, log_probs, region, model):
            status, issue = "wrong", w.rules[0]
            score = min(score, UNCLEAR - 1)
        elif score >= GOOD:
            status = "correct"
        elif score >= UNCLEAR:
            status = "unclear"
        else:
            status = "wrong"
        results.append(WordResult(
            i, w.text, w.spoken, score, status,
            round(start * FRAME_SECONDS, 2), round(end * FRAME_SECONDS, 2),
            heard, issue, _tip(w, status, issue, heard),
        ))

    scored = [r.score for r in results if r.score is not None]
    return LineResult(
        score=int(round(np.mean(scored))) if scored else 0,
        words=results,
        heard=decode(greedy_decode(raw_log_probs, model.blank), model),
        duration=round(T * FRAME_SECONDS, 2),
    )


class Scorer:
    def __init__(self, model=None):
        if model is None:
            from .acoustic import AcousticModel
            model = AcousticModel()
        self.model = model

    def score(self, audio, line):
        words = pronounce_line(line) if isinstance(line, str) else list(line.words)
        return score_log_probs(self.model.log_probs(audio), words, self.model)
