import numpy as np
import pytest

from bolibani.align import AlignmentError, ctc_viterbi, greedy_decode, locate
from bolibani.gurmukhi import normalize
from bolibani.pronounce import pronounce_line
from bolibani.scoring import WordResult, ends_mid_speech, pauses, score_log_probs

CHARS = list("ਆਦਿਸਚੁਜੁਗਾਨਾਮਕਰਤਪੁਰਖਹੋਇਓਅੰਏੱਲਂੀਈਣੂਭਬੈ")


class FakeModel:
    def __init__(self):
        self.vocab = {"<pad>": 0, "|": 1, '"': 2, "x": 3}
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


def test_locate_finds_line_among_other_speech(model):
    other = model.emissions("ਕਰਤਾ ਪੁਰਖੁ")
    line = model.emissions("ਆਦਿ ਸਚੁ")
    lp = np.concatenate([other, line, other])
    targets = [model.vocab[c] for c in normalize("ਆਦਿਸਚੁ")]
    [(start, end)] = locate(lp, [targets], model.blank)
    assert len(other) <= start < len(other) + 3
    assert len(other) + len(line) - 4 <= end <= len(other) + len(line)


def test_locate_needs_enough_frames(model):
    with pytest.raises(AlignmentError):
        locate(np.log(np.full((2, 4), 0.25)), [[2, 3, 2]], blank=0)


def test_locate_keeps_lines_in_order(model):
    def ids(text):
        return [model.vocab[c] for c in normalize(text.replace(" ", ""))]

    parts = [model.emissions(t) for t in ("ਸਚੁ", "ਕਰਤਾ ਪੁਰਖੁ", "ਆਦਿ ਸਚੁ", "ਨਾਮੁ", "ਸਚੁ")]
    lp = np.concatenate(parts)
    edges = np.cumsum([0] + [len(p) for p in parts])
    spans = locate(lp, [ids("ਆਦਿ ਸਚੁ"), ids("ਸਚੁ")], model.blank)
    assert edges[2] <= spans[0][0] and spans[0][1] <= edges[3]
    assert edges[4] <= spans[1][0] and spans[1][1] <= edges[5]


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


@pytest.mark.parametrize("said", ["ਅੰਤ ਕਰਤਾ", "ਅਨਤ ਕਰਤਾ"])
def test_nasal_said_as_tippi_or_n_is_correct(model, said):
    result = score_log_probs(model.emissions(said), pronounce_line("ਅੰਤ ਕਰਤਾ"), model)
    assert statuses(result) == ["correct", "correct"]


def test_dropped_nasal_is_flagged(model):
    result = score_log_probs(model.emissions("ਅਤ ਕਰਤਾ"), pronounce_line("ਅੰਤ ਕਰਤਾ"), model)
    ant = result.words[0]
    assert (ant.status, ant.issue) == ("wrong", "nasal")
    assert "ਅੰਤ" in ant.tip
    assert result.words[1].status == "correct"


def test_tippi_that_doubles_the_next_letter_is_not_a_nasal_check(model):
    result = score_log_probs(model.emissions("ਮਨ ਕਰਤਾ"), pronounce_line("ਮੰਨ ਕਰਤਾ"), model)
    assert result.words[0].issue != "nasal"


def test_skipped_word(model):
    words = pronounce_line("ਸਤਿ ਨਾਮੁ ਕਰਤਾ ਪੁਰਖੁ")
    result = score_log_probs(model.emissions("ਸਤ ਨਾਮ ਪੁਰਖ"), words, model)
    assert result.words[2].status == "missed"
    assert result.words[3].status == "correct"


def test_noise_symbols_do_not_count_as_heard(model):
    words = pronounce_line("ਸਤਿ ਨਾਮੁ")
    lp = model.emissions("ਸਤ ਨਾਮ")
    noise = model.emissions('" x')
    result = score_log_probs(np.concatenate([noise, lp]), words, model)
    assert result.heard == "ਸਤ ਨਾਮ"
    assert all('"' not in w.heard and "x" not in w.heard for w in result.words)


@pytest.mark.parametrize("expected, said", [
    ("ਲਾਇ", "ਲਾਏ"),
    ("ਸਚੁ", "ਸੱਚ"),
    ("ਸੰਤ", "ਸਂਤ"),
    ("ਸਤਿ ਨਾਮੁ ਕਰਤਾ", "ਸਤ ਨਾਮ ਕਰਤੀ"),
])
def test_same_sound_spellings_count_as_correct(model, expected, said):
    result = score_log_probs(model.emissions(said), pronounce_line(expected), model)
    assert statuses(result) == ["correct"] * len(result.words)


@pytest.mark.parametrize("said", ["ਭੀ", "ਪੀ", "ਬੀ"])
def test_bhabha_said_with_its_tone_as_p_or_b_is_correct(model, said):
    result = score_log_probs(model.emissions(f"ਹੈ {said} ਸਚ"), pronounce_line("ਹੈ ਭੀ ਸਚੁ"), model)
    assert statuses(result) == ["correct"] * 3
    assert result.words[1].score == 100


def test_bhabha_heard_as_b_counts_even_if_the_other_sound_is_off(model):
    log_probs = model.emissions("ਸਚ ਬਕ ਨਾਮ")
    k, kh = model.vocab["ਕ"], model.vocab["ਖ"]
    said_k = log_probs[:, k] > np.log(0.5)
    log_probs[said_k, k], log_probs[said_k, kh] = np.log(0.5), np.log(0.4)
    result = score_log_probs(log_probs, pronounce_line("ਸਚੁ ਭਖ ਨਾਮੁ"), model)
    assert result.words[1].heard == "ਬਕ"
    assert result.words[1].status == "correct"


def test_p_word_still_needs_p(model):
    result = score_log_probs(model.emissions("ਬੀ"), pronounce_line("ਪੀ"), model)
    assert result.words[0].score < 100


@pytest.mark.parametrize("said", ["ਮੋਹ", "ਮੋ"])
def test_unheard_soft_final_haha_is_not_marked_down(model, said):
    result = score_log_probs(model.emissions(f"ਸਚ {said} ਨਾਮ"), pronounce_line("ਸਚੁ ਮੋਹੁ ਨਾਮੁ"), model)
    assert statuses(result) == ["correct"] * 3
    assert result.words[1].score == 100


@pytest.mark.parametrize("expected, said", [("ਮੋਹੁ", "ਮੋਤ"), ("ਮੋਹੁ", "ਤੋ"), ("ਹੋਇ", "ਓਇ"), ("ਨਾਮੁ", "ਨਾ")])
def test_other_missing_or_changed_sounds_still_lose_marks(model, expected, said):
    result = score_log_probs(model.emissions(f"ਸਚ {said} ਪੁਰਖ"), pronounce_line(f"ਸਚੁ {expected} ਪੁਰਖੁ"), model)
    assert result.words[1].score < 80


@pytest.mark.parametrize("word", ["ਹੋਹਿ", "ਪੋਹਿ"])
@pytest.mark.parametrize("ending", ["ਹ", "ਹਿ"])
def test_hohi_and_pohi_are_accepted_with_or_without_the_sihari(model, word, ending):
    result = score_log_probs(model.emissions(f"ਸਚ {word[:2]}{ending} ਨਾਮ"), pronounce_line(f"ਸਚੁ {word} ਨਾਮੁ"), model)
    assert statuses(result) == ["correct"] * 3
    assert result.words[1].score == 100
    assert result.words[1].issue is None


def test_other_silent_siharis_are_still_flagged(model):
    result = score_log_probs(model.emissions("ਸਚ ਮੋਹਿ ਨਾਮ"), pronounce_line("ਸਚੁ ਮੋਹਿ ਨਾਮੁ"), model)
    assert result.words[1].issue == "silent_sihari_haha"


def test_one_wrong_sound_is_partial_credit(model):
    result = score_log_probs(model.emissions("ਕਰਤਾ"), pronounce_line("ਕਰਤਾ"), model)
    partial = score_log_probs(model.emissions("ਕਰਦਾ"), pronounce_line("ਕਰਤਾ"), model)
    assert result.words[0].score == 100
    assert 40 <= partial.words[0].score < 100


LONG_LINE = "ਸਤਿ ਨਾਮੁ ਕਰਤਾ ਪੁਰਖੁ ਆਦਿ ਸਚੁ ਜੁਗਾਦਿ ਸਚੁ"


def test_unrelated_speech_is_not_this_line(model):
    result = score_log_probs(model.emissions("ਲਾਏ ਹੋਈ ਓਅੰ ਖਰਾ ਮੀਲ ਲੂਣ ਕੀਲ ਗੋਹ"), pronounce_line(LONG_LINE), model)
    assert result.off_target and not result.partial
    assert result.score == 0
    assert {w.status for w in result.words} == {"missed"}


def test_silence_is_not_this_line(model):
    silence = np.log(np.full((80, len(model.vocab)), 0.01))
    silence[:, model.blank] = np.log(0.9)
    result = score_log_probs(silence, pronounce_line(LONG_LINE), model)
    assert result.off_target
    assert result.score == 0


def test_first_part_only_is_partial(model):
    result = score_log_probs(model.emissions("ਸਤ ਨਾਮ ਕਰਤਾ"), pronounce_line(LONG_LINE), model)
    assert result.partial and not result.off_target
    assert [w.status for w in result.words[:3]] == ["correct"] * 3
    assert {w.status for w in result.words[4:]} == {"missed"}


def test_start_of_long_line_is_partial(model):
    line = "ਸਤਿ ਨਾਮੁ ਕਰਤਾ ਪੁਰਖੁ ਆਦਿ ਸਚੁ ਜੁਗਾਦਿ ਸਚੁ ਹੋਈ ਲੂਣ ਕੀਲ ਗੋਹ ਮੀਲ ਖਰਾ ਨਾਮੁ ਕਰਤਾ"
    result = score_log_probs(model.emissions("ਸਤ ਨਾਮ ਕਰਤਾ"), pronounce_line(line), model)
    assert result.coverage < 0.25
    assert result.partial and not result.off_target
    assert [w.status for w in result.words[:3]] == ["correct"] * 3


def test_too_little_heard(model):
    result = score_log_probs(model.emissions("ਸਤ"), pronounce_line(LONG_LINE), model)
    assert result.off_target and result.too_little


def test_different_speech_is_not_too_little(model):
    result = score_log_probs(model.emissions("ਲਾਏ ਹੋਈ ਓਅੰ ਖਰਾ ਮੀਲ ਲੂਣ ਕੀਲ ਗੋਹ"), pronounce_line(LONG_LINE), model)
    assert result.off_target and not result.too_little


def test_ends_mid_speech():
    t = np.arange(16000 * 3) / 16000
    voice = 0.2 * np.sin(2 * np.pi * 200 * t)
    trailing_silence = voice.copy()
    trailing_silence[-4000:] = 0
    assert ends_mid_speech(voice)
    assert not ends_mid_speech(trailing_silence)
    assert not ends_mid_speech(np.zeros(16000 * 3))


def test_cut_off_last_word_is_not_counted_wrong(model):
    lp = model.emissions("ਸਤ ਨਾਮ ਕਰਤਾ ਪ")[:-2]
    words = pronounce_line("ਸਤਿ ਨਾਮੁ ਕਰਤਾ ਪੁਰਖੁ")
    plain = score_log_probs(lp, words, model)
    cut = score_log_probs(lp, words, model, cut_off=True)
    assert plain.words[3].status != "correct"
    assert cut.cut_off
    assert cut.words[3].status == "cut" and cut.words[3].score is None
    assert statuses(cut)[:3] == ["correct"] * 3
    assert cut.score > plain.score


def test_cut_off_ignored_when_last_word_correct(model):
    lp = model.emissions("ਸਤ ਨਾਮ ਕਰਤਾ ਪੁਰਖ")
    result = score_log_probs(lp, pronounce_line("ਸਤਿ ਨਾਮੁ ਕਰਤਾ ਪੁਰਖੁ"), model, cut_off=True)
    assert not result.cut_off
    assert statuses(result) == ["correct"] * 4


def test_full_line_is_neither(model):
    result = score_log_probs(model.emissions("ਸਤ ਨਾਮ ਕਰਤਾ ਪੁਰਖ ਆਦ ਸਚ ਜੁਗਾਦ ਸਚ"), pronounce_line(LONG_LINE), model)
    assert not result.off_target and not result.partial
    assert result.coverage == 1.0


def test_exception_word_is_scored_by_spoken_form(model):
    words = pronounce_line("ੴ ਸਤਿ ਨਾਮੁ")
    result = score_log_probs(model.emissions("ਇਕ ਓਅੰਕਾਰ ਸਤ ਨਾਮ"), words, model)
    assert statuses(result) == ["correct"] * 3


def test_borderline_correct_word_gets_a_tip(model):
    good = score_log_probs(model.emissions("ਕਰਤਾ"), pronounce_line("ਕਰਤਾ"), model).words[0]
    close = score_log_probs(model.emissions("ਕਰਦਾ"), pronounce_line("ਕਰਤਾ"), model).words[0]
    assert good.status == "correct" and good.tip is None
    assert close.status == "correct" and close.score < 80
    assert close.tip.startswith("Almost right") and "ਕਰਦਾ" in close.tip


def test_cut_off_partial_keeps_unsaid_words_missed(model):
    lp = model.emissions("ਸਤ ਨਾਮ ਕਰਤਾ")[:-2]
    result = score_log_probs(lp, pronounce_line(LONG_LINE), model, cut_off=True)
    assert result.partial
    assert {w.status for w in result.words[4:]} == {"missed"}
    assert all(w.score == 0 for w in result.words[4:])


def test_pauses_at_marks_and_mid_phrase():
    sr = 16000
    audio = np.sin(np.arange(4 * sr) * 0.3).astype(np.float32)
    audio[int(0.95 * sr):int(1.25 * sr)] = 0
    audio[int(2.45 * sr):int(2.95 * sr)] = 0
    spans = [(0.0, 0.9), (1.3, 1.9), (1.95, 2.4), (3.0, 3.4), (3.5, 3.9)]
    words = [WordResult(i, "w", "w", 90, "correct", a, b, "") for i, (a, b) in enumerate(spans)]
    words[4].status, words[4].score = "missed", 0
    found = pauses(audio, words, [(0, "v"), (1, "y"), (3, "v")])
    assert [(p.word, p.type, p.paused) for p in found] == [(0, "v", True), (1, "y", False), (2, None, True)]
    assert found[2].seconds >= 0.45
