# Boli-Bani-Buddy

A Santhya tutor for Gurbani. The student sees a line of Bani, recites it, and gets
word-by-word feedback on pronunciation (shudh uchaaran) with a score.

Gurbani is not always read the way it is written. Laga-matra such as a final aunkar
(ਨਾਮੁ → *naam*) or a final sihari (ਹੁਕਮਿ → *hukam*) are grammar markers, not sounds.
Boli-Bani-Buddy turns each written word into its expected spoken form and checks the
student's recitation against that form.

## Roadmap

| Phase | Scope | Status |
|---|---|---|
| 1 | Gurbani data (BaniDB) + pronunciation rules engine | done |
| 2 | Speech scoring: Punjabi speech model + forced alignment against the spoken form, per-word scores | done (thresholds need tuning on real recordings) |
| 3 | Web app: show line, record, highlight words, play/explain corrections | |
| 4 | Student progress, scores and streaks; more Banis | |

## Pronunciation rules

| Rule | Example |
|---|---|
| Final aunkar is silent | ਨਾਮੁ → ਨਾਮ (*naam*) |
| Final sihari is silent | ਸਤਿ → ਸਤ (*sat*) |
| Aunkar on a final ਹ is spoken | ਰਾਹੁ (*raahu*) |
| Sihari on a final ਹ after an *a* sound is spoken as *eh* | ਕਰਹਿ (*kareh*) |
| Sihari on a final ਹ after *e/o/u* is silent | ਹੋਹਿ → ਹੋਹ (*hoh*) |
| One-letter words keep aunkar | ਸੁ (*su*) |
| Number after ਮਹਲਾ is read as an ordinal | ਮਹਲਾ ੫ → *mahalaa panjvaa(n)* |
| Fixed words | [data/pronunciation_exceptions.json](data/pronunciation_exceptions.json) |

The reference standard is the BaniDB transliteration; the test suite checks every word of
Japji Sahib against it. Pronunciation differs slightly between sampradayas, so the
exceptions list should be reviewed by a Giani before use in teaching.

## How scoring works

1. Meta's [MMS](https://huggingface.co/facebook/mms-1b-all) speech model (Punjabi adapter) turns
   the recording into per-frame Gurmukhi character probabilities (20 ms frames).
2. A CTC Viterbi alignment places each expected *spoken* character in time.
3. Each word is scored by goodness of pronunciation: how close the expected characters are to
   the model's best guess over the frames they occupy (0–100).
4. For words a rule changed (ਨਾਮੁ → ਨਾਮ), the written form is also tried on the same audio. If it
   fits better, the student read the grammar marker aloud and gets the rule as the correction.
5. Each word gets a status (`correct` ≥ 70, `unclear` ≥ 40, `wrong`, `missed`), its start/end
   time, what was heard there, and a tip.

The model is about 3.9 GB, downloads on first use to the Hugging Face cache, and runs on CPU.
Another wav2vec2 CTC model can be used with `--model <id> --lang ""`.

## Usage

```bash
pip install -r requirements.txt
python -m bolibani --pauri 1
python -m bolibani --text "ਆਦਿ ਸਚੁ ਜੁਗਾਦਿ ਸਚੁ ॥"
python -m bolibani.score recording.wav --line 14
python -m bolibani.score recording.wav --text "ਆਦਿ ਸਚੁ ਜੁਗਾਦਿ ਸਚੁ ॥" --json
pytest
```

Add another Bani from BaniDB (`python scripts/fetch_bani.py <bani_id> <slug>`):

```bash
python scripts/fetch_bani.py 2 japji_sahib
```

## Layout

```
bolibani/        gurmukhi text, rules engine, bani loader, alignment, acoustic model, scoring, CLIs
data/banis/      Bani text from BaniDB
data/pronunciation_exceptions.json
scripts/         data fetching
tests/
```

Gurbani text, transliteration and translation: [BaniDB](https://banidb.com).
