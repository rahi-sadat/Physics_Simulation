# Evidence for the defence: Living Physics against general AI models

> Development-phase test of answering written questions, a task Living Physics does not do; superseded by [docs/ai-sim-benchmark](ai-sim-benchmark/README.md).

*Measured 4–5 December 2026 on commit `a0c92b0` (main) plus the uncommitted `benchmark/`
folder. Nothing in this report is committed.*

This report answers the two questions a reviewer will ask, "why not just give the image
to ChatGPT or Gemini?" and "how accurate is it?", with measurements. It covers the six
planned contributions; the table says how far each one got.

| # | Contribution | Status |
|---|---|---|
| 1 | Head-to-head benchmark against AI models | **Measured** on 40 figures for Living Physics, ChatGPT (GPT-6.2), Claude Opus 5.5 and Gemini (web app), with 3 runs on the 10 hardest figures for each AI model. |
| 2 | AI answer checker built on the app's solver | **Built and evaluated** (`benchmark/checker.py`) |
| 3 | Correctness certificate on every answer | **Computed for every benchmark figure** (`benchmark/certificate.py`). Not yet shown in the app's UI. |
| 4 | Bangla problem text → simulation | **Not built.** Status and plan in §4. |
| 5 | Predict-first teaching mode + small user study | **Study kit ready** (`docs/study/`). The study itself needs real students. |
| 6 | Own dataset and offline privacy | **Written up** in §6, with the caveats the code shows. |

**Most important open task:** a person must check the answer key (`benchmark/gold.yaml`,
41 items, all still `review: draft`) against the images. It was transcribed by Claude, the
same model family compared here. Until it is reviewed, every number below is provisional,
and Claude's score is an upper bound.

---

## 1. Head-to-head benchmark

### 1.1 What was measured

- **Figures:** 40 textbook figures supplied by the project owner (19 circuits, 11 optics,
  10 mechanics). 17 are phone photos of Bangla board-exam pages, 4 are clean screenshots,
  the rest are scans and rendered illustrations. 33 more images were run through the
  pipeline for routing only. Each figure has a question and an answer key recomputed by an
  independent solver (`benchmark/physics.py`, which does not import the app's code).
- **Living Physics:** the full local pipeline, exactly as the page API runs it (find
  figures → route → detect → read → solve). It sees only the figure crop it finds. Run
  twice over all 70 unique images.
- **Claude Opus 5.5** (`claude-opus-5-5`), run on 4 December 2026 through Claude Code
  agents. Each agent saw only the image and the prompt, copied to an isolated folder, and
  had no code tools, so it worked like a chat model. Run 1 covered all 40 figures; runs 2
  and 3 repeated the 10 hardest (B35, B38, B39, B41, B44, B45, B47, B48, B56, B06) in new
  agents with the items in a different order. Each agent answered 5–8 figures in sequence,
  so figures in one batch shared a context. That is a small departure from "one new chat per
  question".
- **ChatGPT, GPT-6.2** (thinking effort Medium, the account default), at chatgpt.com on
  4–5 December 2026. **Gemini**, at gemini.google.com on 5 December 2026; the model picker
  was recorded as "Hydrogen 4". For both: one new chat per figure, the image pasted and the
  same prompt pasted unchanged, the reply copied with the chat's Copy button
  (`benchmark/manual_run.ps1`). Runs 2 and 3 repeated the same 10 figures as for Claude, each
  in a new chat.
- **Scoring** (`benchmark/score.py`): a quantity is right within 2 % (pendulum periods 3 %),
  and a question is right only when every asked quantity and any requested image description
  are right. Circuit structure is compared by graph isomorphism.

### 1.2 Results

![First-try accuracy](../benchmark/chart_accuracy.png)

| | Living Physics | ChatGPT (GPT-6.2) | Claude Opus 5.5 | Gemini (web) |
|---|---|---|---|---|
| Questions fully correct, first try | 38 % (15/40) | 98 % (39/40) | 100 % (40/40) | 92 % (37/40) |
| Questions fully correct, average over repeats | 38 % | 97 % | 98 % | 91 % |
| — circuits | 26 % (5/19) | 95 % (18/19) | 100 % (19/19) | 89 % (17/19) |
| — optics | 36 % (4/11) | 100 % (11/11) | 100 % (11/11) | 91 % (10/11) |
| — mechanics | 60 % (6/10) | 100 % (10/10) | 100 % (10/10) | 100 % (10/10) |
| — phone photos | 12 % (2/17) | 100 % (17/17) | 100 % (17/17) | 82 % (14/17) |
| — clean screenshots | 100 % (4/4) | 75 % (3/4) | 100 % (4/4) | 100 % (4/4) |
| Book's printed answers matched (12 quantities, 8 figures) | 0 % (0/12) | 100 % (12/12) | 100 % (12/12) | 83 % (10/12) |
| Circuit structure read correctly | 47 % (9/19) | 95 % (18/19) | 89 % (17/19) | 100 % (19/19) |
| Circuit values read correctly | 39 % (43/111) | 94 % (104/111) | 92 % (102/111) | 100 % (111/111) |
| Values not in the figure, stated as fact | 11 | 3 | 4 | 3 |
| Values it could not read, shown as "assumed" | 30 | 0 | 0 | 0 |
| Same answer when asked again | 100 % (41/41, full second run) | 90 % (9/10) | 90 % (9/10) | 60 % (6/10) |
| Seconds per figure | 13.9 (CPU laptop, local) | not timed | not timed | not timed |
| Figure found and routed to the right domain (70 images) | 96 % (67/70) | – | – | – |

A chat reply has no way to mark a value as a guess, so the "assumed" row is 0 for every AI
model by construction. "Same answer when asked again" for the AI models is over the 10
figures asked three times each, in new chats.

Full per-figure table: [`benchmark/results.md`](../benchmark/results.md).
Raw outputs: `benchmark/runs/`.

### 1.3 What the numbers say

**On first-try accuracy, all three AI models are far ahead.** Claude answered 40/40,
ChatGPT 39/40 and Gemini 37/40; Living Physics answered 15/40. On phone photos the gap is
largest (17, 17 and 14 of 17 against 2). The 12 quantities whose answers are printed in the
book do not depend on the transcribed key, and the gap is the same there (12, 12 and 10 of
12 against 0). The claim "beats AI models" **cannot be made** on accuracy. The measured case
for the system is different and still strong:

1. **Repeatability.** Living Physics gave the same answer on a full second run for every
   figure (41/41). Asked the same 10 hard figures three times in new chats, ChatGPT changed
   its answer on 1 (B06: 3.53 m/s² twice, 3.65 once), Claude on 1 (B56: image distance +30 cm
   once, −30 cm twice) and Gemini on 4 (B35, B39, B48, B56). A student who asks twice can see
   two different numbers. These are small counts; read them as examples, not rates.
2. **The AI errors that remain are mostly calculation, not reading.** Gemini read every
   circuit's structure and all 111 values correctly, yet got 2 circuits wrong (B35 on all
   three runs, B43) because its arithmetic did not follow from the circuit it had itself
   read. ChatGPT's one first-try miss (B70) is the same kind: right circuit, answer with the
   wrong sign. The answer checker (§2) names exactly this cause on every one of them. This is
   the strongest argument for pairing an AI reader with an exact solver.
3. **Honesty about what was read.** When Living Physics cannot read a value it shows it as
   *assumed* (30 such values) and asks the student to confirm. The AI models stated 3–4
   numbers each that differ from the figure (Claude in B41, B46, B72), with nothing to mark
   them. Their final answers were mostly still right in those cases.
4. **Correctable.** When Living Physics read a circuit's structure correctly (9 circuits),
   9 value edits in total make all of them exact (B35 needs 3, B47 4, B43 and B44 one each,
   the other five none). That is about one correction per circuit,
   after which the answer is exact and comes with the checks in §3. A wrong chat answer
   can only be re-asked.
5. **Verifiable.** Every Living Physics answer carries its physical checks (§3), and the
   solver itself agrees with an independent solver on all 32 key quantities (§2.1).
6. **Local.** It runs offline on a laptop (§6). ChatGPT, Claude and Gemini need the
   internet and receive the student's image.

**Where Living Physics loses, and why.** Clean screenshots: 4/4. Phone photos: 2/17. The
failures are in reading, not solving. On 10 of 19 circuits the wire structure came out
wrong. On the 9 with the right structure, 43 of 52 values (83 %) were read correctly, and
the other 9 values are the "one correction per circuit" above. Three
optics figures were misrouted (B31 to no domain, B65 and B66 to circuits). Three photo
circuits (B33, B36, B40) print some values in the page text outside the figure, which the
figure-only pipeline cannot see. AI models see the whole page.

### 1.4 Caveats

- **Answer key not reviewed** (see top). The key was transcribed by Claude. Where Claude
  misreads a figure, the key could carry the same misreading and score Claude as correct.
  The book-answer row is free of this, but covers only 8 figures.
- **Small set.** 40 figures; don't over-read differences of one or two items.
- **Image set chosen by the project owner.** Several mechanics and optics figures are
  generated illustrations, not book scans (style `rendered`).
- **Claude was run through Claude Code agents,** not the claude.ai chat or the API.
  ChatGPT and Gemini were run by hand in their web chats, with the account's own settings
  (personalisation, memory) left as they were. For every AI model only 10 figures were
  repeated (3 runs each), not 5 runs on all 40.
- **Gemini's model name** is recorded as the web app showed it ("Hydrogen 4"). Check it
  against the model picker before quoting it.
- **Copied replies.** ChatGPT's Copy button saved 4 replies (B43–B46, run 1) as escaped
  Markdown (a backslash at each line end, spaces as `&#x20;`). The scorer undoes that
  before parsing (`parse_reply` in `score.py`); the raw files are left as saved.
- **Sign conventions.** An answer with the right size and the opposite sign is scored as
  wrong (ChatGPT B70, Gemini B56, Claude B56 repeats). The same rule applies to every
  system.
- **Living Physics timing** is on the owner's laptop CPU.

### 1.5 Reproduce

```powershell
.venv\Scripts\python.exe benchmark\check_gold.py      # answer key is self-consistent (mismatches: 0)
.venv\Scripts\python.exe benchmark\run_system.py      # Living Physics, ~15 min
.venv\Scripts\python.exe benchmark\score.py           # benchmark\results.md
.venv\Scripts\python.exe benchmark\make_charts.py     # benchmark\chart_accuracy.png
```

### 1.6 Adding more models or runs

Run `benchmark/manual_run.ps1 -Label <name>` (web chat, clipboard helper) or
`run_llm.py api` (API key), as described in [`benchmark/README.md`](../benchmark/README.md).
Record the exact model name and date. Then rerun `score.py`, `checker.py` (both modes) and
`make_charts.py`; every table updates by itself.

---

## 2. AI answer checker

`benchmark/checker.py` judges an AI model's answer with the app's own solver. For each reply
it does three things:

1. **Self-consistency.** It solves the circuit the model says it read with the app's MNA
   solver (`backend/domains/circuit/solver/mna.py`). If the stated number does not follow
   from that circuit, the model made a calculation error.
2. **Reading.** It compares the model's circuit with the confirmed circuit, the one the
   student sees and can correct in the app. Any different value or wire is named.
3. **Answer.** It simulates the confirmed circuit and marks the model's answer as consistent
   or wrong, with the reason.

Optics and mechanics replies are checked against the lens, mirror and motion formulas on
the confirmed parameters.

### 2.1 The solver it relies on

The app's MNA solver reproduces the independent reference solver on **all 32** circuit
quantities in the key to within 0.1 % (26 to one part in a million; largest difference
0.054 %, from the app modelling a closed switch as 1 mΩ and adding 1 mΩ to ideal cells
wired directly in parallel).

### 2.2 Results ([`benchmark/checker_results.md`](../benchmark/checker_results.md))

Real replies (60 per model = 40 first runs + 20 repeats), checked against the confirmed
circuit:

| | ChatGPT (GPT-6.2) | Claude Opus 5.5 | Gemini (web) |
|---|---|---|---|
| Checker verdict agrees with the answer key | 60/60 | 60/60 | 60/60 |
| Wrong answers caught | 2/2 | 2/2 | 9/9 |
| Correct answers wrongly flagged | 0/58 | 0/58 | 0/51 |
| Circuit readings that match the confirmed circuit exactly | 32/33 | 31/33 | 33/33 |

What the checker said about the 13 wrong answers:

- **Calculation error** (the stated number does not follow from the circuit the model itself
  read): ChatGPT B70; Gemini B35 (all 3 runs), B39 (2 runs), B43.
- **Sign convention** ("same size, opposite sign"): Claude B56 (2 runs); Gemini B48 (1 run),
  B56 (2 runs).
- **Wrong number** (mechanics, no circuit to trace): ChatGPT B06 in one repeat (3.65 m/s²
  against 3.531).

None of the real wrong answers came from a misreading, so misreadings were injected to test
that case. Each correct reply was corrupted in one of three realistic ways, and for
misreadings the answer was recomputed *correctly from the wrong reading*. A reply like that
is internally consistent, and only a check against the figure can catch it. Totals over the
three models' replies:

| Injected error | Injected | Caught | Right cause named |
|---|---|---|---|
| Calculation slip (circuits) | 54 | 54 | 54 |
| Calculation slip (optics, mechanics) | 44 | 44 | – (no structured reading to trace) |
| Misread value (circuits) | 45 | 45 | 45 |
| Misread wire (circuits) | 46 | 46 | 42 |

In the 4 moved-wire cases where the named cause is wrong, the checker still flags the
reply, but it points at a different component from the one that was moved.

Example finding (B33, misread value): *"value of R: model read 300.0, figure says 30"*.

**Without a human, using the app's own reading** (`checker.py --reference system`,
[`checker_results_system_ref.md`](../benchmark/checker_results_system_ref.md)): the app's
reading had the right network on 9 of 19 circuits (15 of each model's 33 circuit replies).
On those, the app agreed with the AI answer 4–5 times per model. Most disagreements came
from the app's own misread values (B35, B43, B44, B47), not from the AI: of the 10–11
disagreements per model, the AI answer was in fact right in 10 (ChatGPT), 10 (Claude) and
6 (Gemini). The other 18 replies could not be checked until the student confirms the
reading.
So the checker is reliable **after** the student confirms the circuit. Before that, a
disagreement means "look at this component", not "the AI is wrong".

**Pitch that the data supports:** *a neural reader proposes the circuit; an exact solver
checks every number against the confirmed figure and says which component or which step is
wrong.* Given how well Claude reads photos (§1), the natural next step is to use an AI
reading as one more input to the app's editor, with the solver and the certificate as the
judge. The Gemini result makes the case concrete: it read every circuit perfectly and still
gave wrong answers on two of them, and the solver catches exactly that. The optional Gemini
crop reader (`backend/core/ocr_label_reader.py`) is the start of this.

---

## 3. Correctness certificates

`benchmark/certificate.py` builds a certificate for every benchmark figure the app solved
(38 of 40), from the app's own outputs. Full list:
[`benchmark/certificates.md`](../benchmark/certificates.md).

| Domain | Check | Pass | Fail | n/a |
|---|---|---|---|---|
| circuit | Kirchhoff's current law (largest net node current ≤ 1e-9 A) | 18 | 1 | 0 |
| circuit | power balance (sources = losses, relative error ≤ 1e-9) | 17 | 2 | 0 |
| circuit | units of every value | 19 | 0 | 0 |
| circuit | every value read, none assumed | 7 | 12 | 0 |
| circuit | matches the book's printed answer | 0 | 8 | 11 |
| optics | printed drawing agrees with the lens/mirror formula (≤ 5 %) | 3 | 5 | 1 |
| optics | magnification sign and size from the arrows | 6 | 2 | 0 |
| optics | units | 8 | 0 | 0 |
| mechanics | energy conservation over the motion (drift ≤ 1e-6) | 8 | 0 | 2 |
| mechanics | units | 9 | 0 | 0 |
| mechanics | every value read, none assumed | 0 | 9 | 0 |

How to read it:

- **The physical checks pass almost everywhere, as they should.** The exceptions are
  informative. B37 has two ideal cells in parallel, which the solver repairs with a
  least-squares fit, leaving a 1.3 µA KCL residual. B40's reading is an open loop where only
  picowatts flow, so the power balance is dominated by leakage.
- **A passing physical check does not mean the figure was read right.** A misread circuit
  still conserves current. The *values* and *book* rows carry that information. They are
  what tells the student how much to confirm.
- The circuit residuals are the ones the app's MNA solver already returns with every
  solution (`solution.invariants`). The mechanics energy check integrates the scene the app
  read, in Python, with the same equations of motion. It does not run the app's TypeScript
  integrator.

**Still to do in the app:** the frontend solver (`frontend/src/domains/circuit/solver/mna.ts`)
computes the same invariants but only raises a warning when one fails. Showing a small
"checks" panel next to each answer (KCL ✓, power ✓, units ✓, 3 values assumed, book ✓/–)
would put the certificate in front of the student. That is a UI change, left for a commit
of its own.

---

## 4. Bangla problem text → simulation (status)

The `origin/feature/bangla-text-sim` branch has the ProblemSpec schema and feature flag
(`backend/text2sim/spec.py`, `settings.py`), a lossless Bangla/English normaliser for digits
and units with tests (`normalize.py`, 133 test lines), a gold-spec loader
(`dataset.py`), an annotation guide (`docs/text2sim/dataset.md`), and 29 seed problems
written for the project (`data/bn_problems/seed.jsonl`).

The extractor (text → filled ProblemSpec) is **not written yet**, and the annotation guide
itself says the seed problems are for testing the pipeline, not for evaluation. To finish
the contribution as planned:

1. Write the extractor for 2–3 problem types: series/parallel resistance, the thin-lens
   formula and, if time allows, the incline block.
2. Annotate 30–50 **real textbook** Bangla problems with gold answers in the guide's format.
   That dataset is the publishable part.
3. Run the same comparison on them: extractor + solver against the AI models, scored by the
   existing `score.py` rules, with Bangla digits and units left as printed.

---

## 5. Predict-first study (kit ready)

[`docs/study/predict-first-study.md`](study/predict-first-study.md) has the protocol (8–10
classmates, app vs chat explanation, 10 minutes), the consent text, a 10-question quiz with
its answer key (Q9–Q10 are unpractised control items), and how to report a pilot honestly.
Record answers in `docs/study/responses_template.csv` and run:

```powershell
.venv\Scripts\python.exe docs\study\analyze.py docs\study\responses.csv
```

It reports pre/post means, raw and normalised gains, gains on practised and control items,
and an exact Mann–Whitney test. It was tested on made-up data only. No student data exists
yet, and none is reported here.

---

## 6. Dataset and offline privacy

What the repository supports:

- **Annotated data, reviewed in CVAT.** The 960 px photo detector
  (`models/circuit-photos-960-20261204.MODEL_CARD.md`) was trained on 99 historical CVAT
  images, 119 textbook images with full CVAT annotations (19 diagram crops and 100 phone
  photos, split 70/15/15 by near-duplicate group) and 13 verified hard negatives. Further
  counts are in `docs/data_inventory.md`.
- **A detector fine-tuned at 960 px on phone photos.** Held-out mAP50 rose from 0.42 to 0.84
  on 15 photos and 3 crops (162 boxes); galvanometers are detected for the first time (3 of 4).
- **Present the photo results together.** Better symbol *detection* has not yet become
  better *answers* on photos: end to end, 2 of 17 phone-photo questions are fully correct
  (§1). The remaining errors are in wires and values, and the 18-image held-out split is
  small.
- **Runs locally.** All detection, OCR, segmentation and solving run on the laptop.
  Uploads are read into memory (`await image.read(...)` in `backend/app/main.py`) and jobs
  expire after 15 minutes by default (`ttl_seconds: 900`).
- **Two exceptions, both opt-in, to state in the defence:**
  - *Correction donation.* The corrections endpoint writes the image and the corrected
    netlist to `data/corrections/<id>/` with a consent record. It only does this when the
    student sends a correction.
  - *Optional Gemini crop reader.* `backend/core/ocr_label_reader.py` sends small label crops
    to Google only if `CIRCUIT_LABEL_API_KEY` is set and the request consents. No key is set
    on this machine.
- **Offline lessons.** Lessons download as one HTML file that runs in any browser with
  circuits and optics still live (README, "Build a lesson").

---

## Suggested defence wording (fits the measurements)

> Detection papers recognise parts but don't simulate them. PhET and Falstad simulate, but
> the student builds the circuit by hand. General AI models read diagrams very well: in our
> test ChatGPT, Claude and Gemini answered 37–40 of 40 textbook questions correctly, where
> our pipeline answered 15. But their answers can't be checked or explored, they can change
> when asked again, and even a model that reads the circuit perfectly can still get the
> arithmetic wrong. Our contribution is **printed figure → editable, physically verified, live
> simulation**: the same answer every time, unread values marked instead of guessed, about
> one correction per circuit when the structure is read right, and a solver that checks any
> answer, including an AI model's, and names the wrong component. We measured all of this on
> 40 textbook figures, and we report where the AI model is better.

## Files produced

| File | What |
|---|---|
| `benchmark/results.md`, `results.json`, `results_items.csv` | Head-to-head scores |
| `benchmark/chart_accuracy.png` | Chart in §1 |
| `benchmark/checker.py`, `checker_results.md`, `checker_results_system_ref.md` | AI answer checker and its evaluation |
| `benchmark/certificate.py`, `certificates.md`, `certificates.json` | Correctness certificates |
| `benchmark/runs/claude-opus-5-5-agent/`, `chatgpt-web/`, `gemini-web/` | Raw AI replies (60 per model) |
| `benchmark/runs/system/`, `system_repeat/` | Raw Living Physics outputs, two full runs |
| `docs/study/` | Predict-first study kit |
| `docs/defence-evidence.md` | This report |
