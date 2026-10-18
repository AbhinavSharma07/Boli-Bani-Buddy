import numpy as np
import pytest

from bolibani.align import AlignmentError, ctc_viterbi, greedy_decode
from bolibani.gurmukhi import normalize
from bolibani.pronounce import pronounce_line
from bolibani.scoring import score_log_probs

CHARS = list("ਆਦਿਸਚੁਜੁਗਾਨਾਮਕਰਤਪੁਰਖਹੋਇਓਅੰ")


class FakeModel:
    def __init__(self):
        self.vocab = {"<pad>": 0, "|": 1}
        for ch in CHARS:
            self.vocab.setdefault(ch, len(self.vocab))
        self.blank = 0
        self.word_sep = 1
        self.id_to_char = {i: c for c, i in self.vocab.items()}

    def emissions(self, utterance, frames=3, peak=0.9):
        seq = [0, 0]
        for k, word in enumerate(utterance.split()):
            if k:
                seq += [1, 1]
            for ch in normalize(word):
                seq += [self.vocab[ch]] * frames + [0]
        seq += [0, 0]
        V = len(self.vocab)
        probs = np.full((len(seq), V), (1 - peak) / (V - 1))
        probs[np.arange(len(seq)), seq] = peak
        return np.log(probs)


@pytest.fixture
def model():
    return FakeModel()


def statuses(result):
    return [w.status for w in result.words]


def test_viterbi_recovers_alignment():
    lp = np.log(np.array([
        [0.9, 0.05, 0.05],
        [0.05, 0.9, 0.05],
        [0.05, 0.9, 0.05],
        [0.9, 0.05, 0.05],
        [0.05, 0.05, 0.9],
    ]))
    frame_token, ll = ctc_viterbi(lp, [1, 2], blank=0)
    assert frame_token.tolist() == [-1, 0, 0, -1, 1]
    assert ll == pytest.approx(5 * np.log(0.9))


def test_viterbi_repeated_tokens_need_blank():
    lp = np.log(np.full((2, 3), 1 / 3))
    with pytest.raises(AlignmentError):
        ctc_viterbi(lp, [1, 1], blank=0)


def test_greedy_decode_collapses():
    lp = np.log(np.array([[0.1, 0.9], [0.1, 0.9], [0.9, 0.1], [0.1, 0.9]]))
    assert greedy_decode(lp, blank=0) == [1, 1]


def test_correct_recitation(model):
    words = pronounce_line("ਆਦਿ ਸਚੁ ਜੁਗਾਦਿ ਸਚੁ ॥")
    result = score_log_probs(model.emissions("ਆਦ ਸਚ ਜੁਗਾਦ ਸਚ"), words, model)
    assert statuses(result) == ["correct"] * 4
    assert result.score >= 95
    assert result.heard == "ਆਦ ਸਚ ਜੁਗਾਦ ਸਚ"
    assert [w.heard for w in result.words] == ["ਆਦ", "ਸਚ", "ਜੁਗਾਦ", "ਸਚ"]


def test_word_timings_are_ordered(model):
    words = pronounce_line("ਆਦਿ ਸਚੁ ਜੁਗਾਦਿ ਸਚੁ ॥")
    result = score_log_probs(model.emissions("ਆਦ ਸਚ ਜੁਗਾਦ ਸਚ"), words, model)
    ends = [(w.start, w.end) for w in result.words]
    assert all(s < e for s, e in ends)
    assert all(ends[i][1] <= ends[i + 1][0] for i in range(len(ends) - 1))


def test_wrong_word(model):
    words = pronounce_line("ਆਦਿ ਸਚੁ ਜੁਗਾਦਿ ਸਚੁ ॥")
    result = score_log_probs(model.emissions("ਆਦ ਸਚ ਜੁਗਾਦ ਕਰ"), words, model)
    assert statuses(result) == ["correct", "correct", "correct", "wrong"]
    assert result.words[3].heard == "ਕਰ"
    assert "ਕਰ" in result.words[3].tip


def test_reading_the_written_aunkar_is_flagged(model):
    words = pronounce_line("ਸਤਿ ਨਾਮੁ ਕਰਤਾ ਪੁਰਖੁ")
    result = score_log_probs(model.emissions("ਸਤ ਨਾਮੁ ਕਰਤਾ ਪੁਰਖ"), words, model)
    nam = result.words[1]
    assert nam.status == "wrong"
    assert nam.issue == "silent_aunkar"
    assert "ਨਾਮ" in nam.tip
    assert statuses(result)[2:] == ["correct", "correct"]


def test_reading_the_written_sihari_is_flagged(model):
    words = pronounce_line("ਸਤਿ ਨਾਮੁ")
    result = score_log_probs(model.emissions("ਸਤਿ ਨਾਮ"), words, model)
    assert result.words[0].issue == "silent_sihari"
    assert result.words[1].status == "correct"


def test_skipped_word(model):
    words = pronounce_line("ਸਤਿ ਨਾਮੁ ਕਰਤਾ ਪੁਰਖੁ")
    result = score_log_probs(model.emissions("ਸਤ ਨਾਮ ਪੁਰਖ"), words, model)
    assert result.words[2].status == "missed"
    assert result.words[3].status == "correct"


def test_exception_word_is_scored_by_spoken_form(model):
    words = pronounce_line("ੴ ਸਤਿ ਨਾਮੁ")
    result = score_log_probs(model.emissions("ਇਕ ਓਅੰਕਾਰ ਸਤ ਨਾਮ"), words, model)
    assert statuses(result) == ["correct"] * 3
