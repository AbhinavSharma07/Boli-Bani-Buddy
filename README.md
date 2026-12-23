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
| 3 | Web app: show line, record, highlight words, play/explain corrections | done |
| 4 | Student progress, scores and streaks | done |

## Pronunciation rules

| Rule | Example |
|---|---|
| Final aunkar is silent | ਨਾਮੁ → ਨਾਮ (*naam*) |
| Final sihari is silent | ਸਤਿ → ਸਤ (*sat*) |
| Aunkar on a final ਹ after an *a* sound is spoken | ਰਾਹੁ (*raahu*), ਜੀਅਹੁ (*jeeahu*) |
| Aunkar on a final ਹ after *e/o/i/u* is silent | ਮੋਹੁ → ਮੋਹ (*moh*), ਜਪਿਹੁ → ਜਪਿਹ (*japih*) |
| Sihari on a final ਹ after an *a* sound is spoken as *eh* | ਕਰਹਿ (*kareh*) |
| Sihari on a final ਹ after *e/o/u* is silent | ਹੋਹਿ → ਹੋਹ (*hoh*) |
| One-letter words keep aunkar | ਸੁ (*su*) |
| Number after ਮਹਲਾ / ਮਃ / ਪਾਤਿਸ਼ਾਹੀ is read as an ordinal | ਮਃ ੫ → *mahalaa panjvaa(n)* |
| Fixed words | [data/pronunciation_exceptions.json](data/pronunciation_exceptions.json) |

The reference standard is the BaniDB transliteration; the test suite checks every word of Japji
Sahib against it. Pronunciation differs slightly between sampradayas, so the exceptions list should
be reviewed by a Giani before use in teaching.

## Bani

The app covers **Japji Sahib** (Ang 1–8): Mool Mantar, ਜਪੁ, Pauri 1–38 and the closing Salok,
385 lines, the same in every tradition.

The code also handles other Banis: shabads titled by their opening words, numbered pauris or
saloks, and versions that differ between traditions (SGPC Rehat Maryada, Damdami Taksal, Budha
Dal; BaniDB marks which tradition recites each line). To add one:

```bash
python scripts/fetch_bani.py <banidb_id> <slug> [--numbered Pauri|Salok]
python scripts/check_voice.py <slug> --source google --pause 1
```

then add the slug to `ENABLED_BANIS` in [bolibani/bani.py](bolibani/bani.py). The Bani and Version
dropdowns appear only when there is more than one Bani, or when a Bani differs between traditions.

## How scoring works

1. Meta's [MMS](https://huggingface.co/facebook/mms-1b-all) speech model (Punjabi adapter) turns
   the recording into per-frame Gurmukhi character probabilities (20 ms frames).
2. A CTC Viterbi alignment places each expected *spoken* character in time.
3. Each word is scored by goodness of pronunciation: how close the expected characters are to
   the model's best guess over the frames they occupy (0–100).
4. For words a rule changed (ਨਾਮੁ → ਨਾਮ), the written form is also tried on the same audio. If it
   fits better, the student read the grammar marker aloud and gets the rule as the correction.
5. For words with a tippi or bindi (ਅਸੰਖ, ਅੰਤ, ਭਾਂਡਾ), the word is also tried without its nasal. If
   that fits clearly better (`NASAL_MARGIN`), the nasal was dropped and the tip says so. The
   nasal may be heard as ੰ or as an n/ṇ/m sound (ਖੰਡ is "khand"). A tippi before ਨ or ਮ doubles that
   letter (ਮੰਨੈ is "mannai") rather than adding a nasal, so it is not checked. On Bhai Sahib's
   recitation of all 136 checked nasal words none were flagged. With the nasals removed from
   computer-voice lines, 69% got the nasal tip, 28% were marked wrong or missed for other reasons
   too, and 3% passed as correct. Japji Sahib is written without addak, so there is none to check.
6. Each word gets a status (`correct` ≥ 60, `unclear` ≥ 40, `wrong`, `missed`), its start/end
   time, what was heard there, and a tip.

Scoring compares sounds, not spellings. The speech model writes what it hears in modern Punjabi
spelling (ਲਾਇ → ਲਾਏ, ਸਚ → ਸੱਚ), so tippi/bindi count as one nasal, addak is ignored, and
ਿ/ੀ, ੁ/ੂ, ਇ/ਈ/ਏ, ਉ/ਊ/ਓ count as the same sound. A word's score is the average over its sounds,
so one wrong sound gives partial credit.

ਭ is said with its tone, close to ਪ or ਬ, and the speech model often writes it that way
(Bhai Sahib's ਭੀ is heard as "ਪਿ"). So where ਭ is expected, a ਪ or ਬ sound also counts as correct.
This applies only to ਭ, so ਪ and ਬ words are still checked strictly. The model cannot hear tone, so a
flat ਪ passes too. ਘ, ਧ, ਝ and ਢ need no such rule: on Bhai Sahib's recitation the model hears them
as written.

A ਹ at the end of a word is soft, and the model often misses it (Bhai Sahib's ਖੇਹ is heard as "ਖੇ").
If it is not heard, it is left out of the word's score, unless another consonant was said in its place
(ਖੇਤ for ਖੇਹ still loses marks). A student who drops the ਹ completely therefore passes too.

ਹੋਹਿ and ਪੋਹਿ are accepted with or without a light sound at the end (`EITHER_READING`). The rule says
the sihari is silent, but the model hears a vowel there in Bhai Sahib's recitation. This is temporary,
until a Giani confirms the reading.

Before scoring words, the recitation is checked against the line as a whole: the free
transcription is compared with the expected sounds. Unrelated speech, another line, silence and
noise are answered with "That didn't sound like this line" (score 0, no word marked correct by
chance); a recording with very few sounds gets "We only heard a little"; a recitation that matches
the start of the line is scored as partial, with the unsaid words marked missed.

Pauses are checked from the audio, as guidance only: they never change the score. At each
vishraam mark, a silence of 0.15 s or more counts as paused (green); otherwise the student is
reminded to pause there. A silence of 0.4 s or more where there is no mark is flagged, since
stopping mid-phrase can change the meaning. Missed marks are only a reminder because fast path
often reads through them: Bhai Manpreet Singh Ji's recitation pauses audibly at about one mark
in five, while it stops for 0.4 s at fewer than 3% of unmarked word gaps.

Thresholds were tuned on synthetic recitations of 70 Japji Sahib lines (computer voice, read
correctly and read as written): 90% of correctly read words are marked correct, no correctly
read word is told it read a silent matra aloud, and 65% of silent matras read aloud are caught.
Real voices, especially children's, still need to be checked.

The model is about 3.9 GB, downloads on first use to the Hugging Face cache, and runs on CPU.
Another wav2vec2 CTC model can be used with `--model <id> --lang ""`.

## Listening

`Listen` and `Slowly` read the line aloud, highlighting each word at the moment the reciter says it (from the
word timings found when the voice was checked). Tapping a word
offers its correct pronunciation, slowly, and the student's own recording of it. Voices are given
the spoken form from the rules engine (ਨਾਮ, not ਨਾਮੁ).

| Voice | | Japji Sahib words passing (first 40 lines) |
|---|---|---|
| `google` | Google Translate's Punjabi voice via [gTTS](https://pypi.org/project/gTTS/); needs internet once per line | 81% |
| `mms` | Meta's [mms-tts-pan](https://huggingface.co/facebook/mms-tts-pan), offline, 145 MB | 63% |

Computer voices mispronounce many Gurbani words, so nothing is played unless it has been checked.
`python scripts/check_voice.py <bani> --source google|mms` synthesises every line, scores it with
the speech model like a student's recitation, and records the result in `data/voice/<bani>.json`.
A word's clip is cut from its line (words said alone come out garbled) and is offered only if it
scored at least 80 there; `Listen` is offered only when every word of the line scored at least 70.
A Giani's recitation is used first if there is one (below), then Meta's voice (it sounds more natural for Gurbani), then Google's; everything else
says "Ask your Giani". Generated audio is cached
in `cache/tts/`.

gTTS uses Google Translate's unofficial endpoint and is meant for development only. Before real
students use the app, switch to the official Google Cloud Text-to-Speech API (its free tier covers
a whole Bani). Recordings by a Giani remain the real fix.

Both MMS models are licensed **CC-BY-NC 4.0** (non-commercial use only).

### A Giani's recitation

A recording of a Giani reciting the whole Bani replaces the computer voices wherever it can:

```bash
python scripts/import_recitation.py japji_sahib japji.mp3 --name "Giani ..."
```

It listens to the recording (about a minute per five minutes of audio), finds each line in order,
cuts it out, and scores it like a student's recitation. Every line found plays in the reciter's
voice, words included: the reciter is the authority, and words the checker cannot confirm are
usually just said fast. When a line occurs more than once, the take with the most clear words is kept.
Lines are found eight at a time between their neighbours, so talk, repeats or a pause between lines
do not matter. The recording must start before the first line and contain the lines in order.
Students see "Recited by ..." under the line; lines not found still use the computer voice.
`Slowly` plays the recording at 0.7× speed, time-stretched so the voice keeps its pitch.

The clips and their checks are written to `recitation/`, which is not committed: use only a
recording you have permission to use, and ask the reciter before the app goes public.

## Web app

```bash
python -m bolibani.server
```

On Windows, double-click `start.bat` instead: it starts the server and opens the browser when it is
ready. Close its window to stop the server.

Open http://127.0.0.1:8000. Choose your name, pick a Bani and a pauri or shabad, tap the mic and
recite the line; recording stops by itself when you finish.
Each word turns green, amber, red or grey. Tap a word to see how it is read, the rule behind it,
what was heard, and to replay your own recording of that word. The first check after starting the
server loads the speech model; the very first time this includes the 3.9 GB download.

- `Hints` underlines words whose spoken form differs from the written form
- `Vishraam` marks where to pause: a tall orange bar for a long pause (vishraam), a short light
  bar for a brief one (yamki), from BaniDB's STTM marks (436 in Japji Sahib); also in Larivaar
- `Pronunciation` shows the transliteration (the word in English letters, as it is spoken) under each word
- `Meaning` shows the meaning of the line, in English (Dr. Sant Singh Khalsa) or Punjabi
  (Prof. Sahib Singh, Sri Guru Granth Sahib Darpan), both from BaniDB; the choice is remembered
- `Larivaar` shows the line without spaces, as in the Guru Granth Sahib
- Keyboard: `Space` record/stop, `←` `→` previous/next line

`Learn in parts` teaches a line the way a Giani does in Santhya: one phrase at a time. The line is
split at its pause marks (a one-word piece joins its neighbour), the other words are dimmed, `Listen`
and `Slowly` play just that phrase from the reciter's recording (`/api/speak?word=&to=`), and the
mic checks just that phrase (`first`/`last` on `/api/score`). `Next part` turns green after a good
recitation; after the last part the student recites the whole line. Parts count as practice: they
update "Words to practise" and the streak, but not the line's best score. Offered on the 298 of 385 lines that have two or more parts.
Checked on Bhai Sahib's own phrases (with a second of silence around each, as a recording has),
94% of parts passed; about 3%, very fast run-on phrases such as ਆਵਹੁ ਜਾਹੁ, were not recognised
on their own.

Each student's recitations are saved in `progress.db` (SQLite, `--db` to move it): best score per
line, a streak of days practised in a row, lines practised today against a goal of 10, and
"Words to practise", the words most often missed that were not yet said correctly. Recitations
rejected as "not this line" are not counted. There are no passwords; it is meant for a home or
gurdwara computer. "Practise without saving" skips all of this. Days are counted in the student's own
timezone (the browser sends it), so a streak is right even when the server runs in UTC. In the
"Who is practising?" list, the pencil renames a student and the bin removes them with all their
scores, after asking.

`Today's practice` (under "Words to practise") goes through the student's missed words one at a
time. Each word is practised inside its phrase: the phrase plays in the reciter's voice with the
word outlined, the student says the phrase, and the word leaves the list once it is heard correctly.
Tapping the word plays it alone. Single words are not checked on their own because the speech model
recognises a lone word poorly: only 8 of 30 words spoken alone passed, against 94% of phrases.

The ਪੰ / EN button at the top (also in the "Who is practising?" box) switches all screens, hints,
results, word tips and pronunciation rules to Punjabi. The choice is remembered, and a browser set to
Punjabi starts in Punjabi. The Punjabi text is in [web/strings.js](web/strings.js); the English text
is its own key, so a missing translation falls back to English.

For a public server, start it with `--private`: each browser then sees only the students it added,
instead of everyone's names. Uploads are limited to 10 MB and 60 seconds (checked from the file
header before decoding), names to 40 characters, and at most two recordings are scored at once.

`python -m bolibani.server --save recordings` keeps every recording with its result, for tuning
the scoring thresholds. `--preload` loads the speech model at startup instead of on the first check.

| Endpoint | |
|---|---|
| `GET /api/banis` | available Banis |
| `GET /api/banis/{slug}?tradition=sgpc` | sections with lines and words |
| `GET /api/traditions` | available traditions and the default |
| `GET /api/students`, `POST /api/students` | list or add students (`{"name": ...}`) |
| `PATCH /api/students/{id}`, `DELETE /api/students/{id}` | rename (`{"name": ...}`) or remove a student and their scores |
| `GET /api/students/{id}/progress?bani=` | best scores, streak, today, words to practise |
| `GET /api/rules` | rule explanations |
| `GET /api/status` | whether the speech and voice models are loaded |
| `GET /api/speak?bani=&line=[&word=[&to=]][&slow=true]` | correct pronunciation as WAV: the line, one word, or words `word`..`to` (one phrase) |
| `POST /api/score` | form fields `bani`, `line`, `audio` (WAV/FLAC/OGG), optional `student`, optional `first`/`last` to check one phrase (not saved) → per-word result (+ progress) |

## Command line

```bash
pip install -r requirements-dev.txt
python -m bolibani --section 2
python -m bolibani --text "ਆਦਿ ਸਚੁ ਜੁਗਾਦਿ ਸਚੁ ॥"
python -m bolibani.score recording.wav --line 14
python -m bolibani.score recording.wav --text "ਆਦਿ ਸਚੁ ਜੁਗਾਦਿ ਸਚੁ ॥" --json
pytest
```

Refresh Japji Sahib from BaniDB, or re-check its computer voices (resumable, about 30 minutes):

```bash
python scripts/fetch_bani.py 2 japji_sahib --numbered Pauri
python scripts/check_voice.py japji_sahib --source google --pause 1
```

## Sharing (Tailscale Funnel)

The app runs on this computer; [Tailscale Funnel](https://tailscale.com/kb/1223/funnel) gives it a
public HTTPS link. Viewers need nothing installed, and the link works only while the computer is on.

```bash
python -m bolibani.server --preload --private --db progress-public.db
tailscale funnel --bg 8000              # prints https://<machine>.<tailnet>.ts.net
tailscale funnel --https=443 off        # stop sharing
```

`--private` keeps each visitor's student names to their own browser; a separate database keeps
visitors' progress apart from your own.

## Layout

```
bolibani/        gurmukhi text, rules engine, bani loader, alignment, acoustic model, scoring, server, CLIs
web/             browser app (no build step)
data/banis/      Bani text from BaniDB, with tradition flags per line
data/voice/      which computer-voice clips passed the check
recitation/      a Giani's recitation cut into checked line clips (not committed)
data/pronunciation_exceptions.json
scripts/         data fetching, voice checking, importing a recitation
tests/
```

Gurbani text, transliteration and translation: [BaniDB](https://banidb.com).
