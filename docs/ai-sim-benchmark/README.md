# Can an AI just make the simulation? A benchmark against Living Physics

*Measured 5 December 2026. Nothing here is committed.*

**The question a reviewer will ask:** "ChatGPT, Claude and Gemini can already turn a textbook
figure into an interactive simulation. What does your system add?"

**Short answer, from the measurements below:** Living Physics brings the **student's own printed
figure** to life. The printed block slides down the printed slope and the printed bob swings on the
page photo. Every AI instead drew a **new cartoon** of the figure: 26 of 27 working AI files, and
the one exception was a clean digital drawing. The AIs read printed numbers better than our system
does. But each AI simulation is a new, untested program, and the problems show up when
you move the sliders. One ChatGPT block slid *up* a rough slope by itself and created energy. Two
of Gemini's nine files never ran. The three AIs gave different answers for 4 of the 5 figures where a value
was not printed. Living Physics runs one tested engine on every figure, gives the same output
every time (13 of 13 images), takes unprinted values from the drawing itself, and runs offline.

![Scorecard](chart_scorecard.png)

---

## 1. What was tested

**Figures.** 13 images supplied by the project owner (`C:\Users\saher\Downloads\Responses from AI`).
Eight have AI simulations *and* an image, so both the reading and the physics can be checked:

| # | Figure | Printed values |
|---|---|---|
| F1 | Pendulum, Fig. 10 (Bangla labels) | L = 20 cm, θ = 30° |
| F2 | Pendulum | L = 60 cm, 30° |
| F3 | Smooth incline, Example 7.6 (Bangla page photo) | m = 5 kg, 30°; book answer a = 4.9 m/s² |
| F4 | Rough incline, page 128 (old Bangla page photo) | none |
| F5 | Convex lens PQ → pq (page photo) | u = 50 cm only; f not printed |
| F6 | Convex lens, object inside F | none |
| F7 | Circuit 35 | 10 V, 4 Ω, 1 Ω, 3 Ω, 3 Ω, 1 Ω, two "½" current labels |
| F8 | Wheatstone bridge, Q.81 | P 150, Q 100, R 20, S 10 Ω, E 10 V |

Three more figures have AI simulations but no image in the folder (Question 3 circuit, two
projectiles). For those only the physics was checked. One Gemini file (inclined plane with a
pulley, values "READ" as 3 kg, 1 kg, 25°) matches no figure in the folder and was not scored.

**AI models.** ChatGPT, Claude and Gemini in their web chats, given the image and the full
four-step prompt in [`docs/ai-simulation-prompt.md`](../ai-simulation-prompt.md). Each AI was asked
to produce one self-contained HTML simulation with a values table, live checks, an Explore graph
and a Predict-first mode. Files: `gemini-code-*.html` are Gemini's, Title-case names are Claude's,
snake_case names are ChatGPT's (confirmed by the project owner). 30 unique files, **13,333 lines
of new code, no tests**.

**How each AI file was tested.** Every file was opened in a browser. I recorded the values it
read and the results it showed at the printed values, then moved its own controls to two edge
cases where hand-written physics often breaks:

- **Lens, object exactly at the focus (u = f):** the image must go to infinity.
- **Block on an incline with μ = 0.8 at 30°:** tan 30° = 0.58 < 0.8, so static friction holds the
  block. Acceleration must be 0, and the block must not move.

Results were compared with hand calculations (lens formula, nodal analysis, exact pendulum
period by the arithmetic–geometric mean).

**Living Physics.** [`run_system.py`](run_system.py) runs the same page pipeline the app uses
(find figure → route → detect → read → associate → solve) on all 13 images, on the laptop
CPU. It was run twice. Its edge-case behaviour was checked through its automated tests, not
through these files.

---

## 2. Results

### 2.0 Does the simulation run on the original figure?

![Same figure: augmented print vs AI redraws](chart_original_vs_redraw.png)

| | Living Physics | Claude | ChatGPT | Gemini |
|---|---|---|---|---|
| Simulation runs on the student's original printed figure | **13/13** | **0/10** | **1/10** | **0/7** |

**How this was checked.** For the AIs, I searched every file for an embedded image (`data:image`
or `<img>`) and looked at each page. For Living Physics, I uploaded four figures to the app (lens page
photo, old Bangla incline photo, pendulum, Wheatstone bridge) and captured the live view. All 13
figures passed the app's reconstruction check, which decides whether a figure is shown live.

**What Living Physics shows:**

- **Bangla incline photo (F4):** the printed block is cut out of the photo, the spot where it was
  printed is filled in, and the block slides down the printed slope with force arrows attached.
  [Before](screens/lp_incline_before.jpg), [live](screens/lp_incline_live.jpg).
- **Lens page photo (F5):** the three principal rays are drawn over the printed lens. The F and 2F
  marks and the u, f and v measurements sit on the print. [Screenshot](screens/lp_lens_photo.jpg).
- **Pendulum (F1):** the printed bob and string swing on the page, and the printed position is erased
  behind them. [Screenshot](screens/lp_pendulum_live.jpg).
- **Wheatstone bridge (F8):** current dots flow along the printed wires, and each current and voltage
  is written next to its printed resistor. The assumed galvanometer is marked "?".
  [Screenshot](screens/lp_wheatstone_live.jpg).

**What the AIs show.** Every working AI file except one draws a **new** figure in its own style: a
white canvas, a generic triangle, a different block, a different angle (30° where the print is about
24°). Gemini's copy of the incline also has overlapping labels and raw `$mg$` text. The student has
to match the cartoon back to the book themselves.

The one exception is ChatGPT's projectile (`projectile_motion_simulator.html`). It embedded the
figure, and its computed path follows the printed dashed curve
([screenshot](screens/chatgpt_projectile_overlay.jpg)). That was a clean digital drawing. The ball is
a new marker drawn over the image, not the printed ball moving, and no other ChatGPT file did this.

**Why this matters for a student.** The figure in the book is the one the teacher explains, the exam
prints and the student revises from. When the simulation happens *on that figure*, the student
sees that *this* block, at *this* printed angle, slides. They don't have to work out
whether a redrawn cartoon is the same problem. A redraw can also change the problem without
anyone noticing. In this test the redraws changed the angle on F4 and the object position on F6.

**Fairness note.** The prompt asked the AIs to "draw the figure with the same layout, labels and
values". It did not ask them to animate the original image. A chat model that writes HTML usually
cannot put the uploaded photo's pixels into its page. Even when it can, it then has to find each
printed part in the photo, cut it out and fill in the gap behind it. That is the segmentation and
inpainting pipeline Living Physics runs (detector + SAM 2.1 + scene fitting).

### 2.1 Did the simulation work, and is its physics right?

| | Living Physics | Claude | ChatGPT | Gemini |
|---|---|---|---|---|
| Simulation opens and works | 13/13 images | 10/10 files | 10/10 files | **7/9 files** |
| Physics right at the printed values | 13/13 solved | 10/10 | 10/10 | 7/7 working files |
| Edge cases right | 2/2 (automated tests) | 3/3 | **1/4** | 4/4 |
| Same output on a second run | **13/13 identical** | not tested | not tested | not tested |
| Automated tests behind the physics | 229 frontend + optics suites + 54 backend physics tests, all passing | 0 | 0 | 0 |
| Seconds per image | 5.9–35.3 (median 8.7), CPU | not timed | not timed | not timed |

At the printed values every AI file that ran gave correct physics. Each AI computes the
textbook formula correctly. The failures appear when the student moves away from the printed case,
which is the whole purpose of a simulation:

- **ChatGPT, rough incline (F4), μ = 0.8.** The block starts at rest and **slides up the slope,
  speeding up**: 3.7 m and 3.7 m/s after 2 s. Its own energy check reads *100 % drift*, but the
  animation keeps going. The page itself says the model "does not model static sticking".
- **ChatGPT, Example 7.6 (F3), μ = 0.8.** The block stays still, but the readout says
  *a = −1.89 m/s²*, meaning the block is accelerating up the slope.
- **ChatGPT, lens (F5), object at the focus.** The magnification reads "undefined", and the lens-formula
  check says **PASS while showing an error of 0.033 cm⁻¹**, exactly 1/f. The check passes when the formula fails.
- **Gemini, Circuit 35 (F7) and 60 cm pendulum (F2).** Both files stop mid-script. The browser
  reports a SyntaxError, the canvas stays blank and no control works.
- **Display faults a student would see:** Gemini's worked solutions show raw LaTeX
  (`$F_\parallel = mg\sin\theta…$`) in at least three files. Claude's rough-incline solution shows raw
  code (`${fmt(P.g)}(${sn} − …`). Claude's projectile shows a ✓ beside "0.00 m vs 8.61 m"
  before the run. At u = 2f, Claude's lens says "same size" in the results and "diminished" in
  the worked solution.
- **Checks that cannot fail.** ChatGPT's Circuit 35 KCL check compares I with I_up + I_down,
  where all three come from the same formula. Living Physics' KCL and power residuals come from
  the solved node voltages of the general nodal (MNA) solver (largest residual 4.6 × 10⁻¹⁰ A here).

### 2.2 Reading the figure

| Figure | Living Physics | Claude | ChatGPT | Gemini |
|---|---|---|---|---|
| F1 pendulum 20 cm | θ read; "20" read but not linked to L (1 correction) | ✓ | ✓ | ✓ |
| F2 pendulum 60 cm | ✓ | ✓ | ✓ | file broken |
| F3 Example 7.6 | ✓ | ✓ | ✓ | ✓ |
| F5 lens, u = 50 cm | lens, arrows and F found; "50 cm" read but not used as scale | no file | ✓ | ✓ |
| F7 Circuit 35 | wiring ✓; 3 values not read, shown as assumed (3 corrections) | **½ read as two ½ Ω resistors**: answer 1.6 V instead of 1.667 V | ✓ | file broken |
| F8 Wheatstone bridge | ✓ all values and wiring | ✓ | ✓ | no file |
| **Printed values read right** | **3/6** | 4/5 | **6/6** | 3/3 |

**The AIs read printed numbers better than Living Physics.** Say so in the defence. Every value
Living Physics missed is shown to the student as *assumed*, so nothing is hidden. It takes about one
to three corrections per figure. All three AIs also marked their guesses as assumed when the
prompt asked them to.

### 2.3 Same figure, different answers

![Same figure, different answers](chart_disagreement.png)

When a value is not printed, each AI invents one, and each invents a different one:

- **F5 lens:** ChatGPT guessed f = 32.1 cm (v = 89.7 cm) and Gemini guessed 35 cm (v = 116.7 cm). The
  image is drawn at 92 cm.
- **F6 lens:** the AIs gave three different magnifications (3.33, 1.67 and 4.0). The drawing shows
  about 3.5. ChatGPT placed the object at 0.4 f, while the drawing puts it at 0.72 f.
- **F4 incline:** all three AIs used 30°. The slope is drawn at about 24°. Gemini's table calls
  its 30° "measured".
- **F8 bridge:** the galvanometer current was 5.71 mA from Claude (guessed 50 Ω) and 8.70 mA from ChatGPT
  (guessed 10 Ω).
- **F7 circuit:** 1.6 V from Claude and 1.667 V from ChatGPT. The correct answer is 1.667 V.

Living Physics takes unprinted quantities from the **drawing's own geometry**. It measured the
slope at 23.7° relative to the photographed floor. It found the focal points from the printed F and 2F
marks and the image from the printed arrow (u/f = 0.72, m ≈ 3.5). Where nothing can be measured,
it uses a fixed default (an ideal galvanometer), the same one every time.

### 2.4 Everything side by side

![Capabilities](chart_capabilities.png)

Per-file details: [`findings.json`](findings.json). Living Physics outputs:
`system_runs/run1/` and `system_runs/run2/`.

---

## 3. What an AI simulation cannot give a student

1. **The simulation on the student's own figure.** 26 of 27 working AI files drew a new cartoon.
   Living Physics animates the printed parts in place: the printed block slides and the printed bob
   swings on the page photo. It fills gaps from the printed geometry instead of round numbers
   (30°, f = 10 cm). See §2.0.
2. **A guarantee that the physics is right.** Each AI answer is a new program written for that one
   figure: 30 programs and 13,333 lines here, none of them tested. Bugs differ from file to file and
   only appear in cases the student has not tried yet. The student is the one person who cannot judge them.
   Living Physics runs **one engine for every figure**, backed by 283+ passing automated tests,
   including the two edge cases above. A bug fixed once is fixed for every figure.
3. **One answer.** Ask three AIs and you get three focal lengths, three magnifications and two
   galvanometer currents. Run Living Physics twice and you get the same output (13/13 images, timings aside).
4. **A file that always works.** Two of nine Gemini files were cut off and never ran. A student
   cannot tell an unfinished file from a slow one.
5. **Privacy and offline use.** Every AI run sends the student's photo to a company's server and
   needs the internet. Living Physics ran on the laptop CPU.
6. **No prompt expertise needed.** These results came from a long expert prompt (about 40 lines). A student typing
   "make a simulation" gets less. Living Physics needs one photo.

## 4. Where the AIs are better (say this before the teacher does)

- **Reading printed numbers:** ChatGPT 6/6 and Claude 4/5, against Living Physics 3/6. The AIs see the
  whole page, including text outside the figure. Living Physics missed L = 20 cm (printed in
  a Bangla sentence), the "50 cm" scale and three values in Circuit 35.
- **Explanations:** the AI worked solutions are long and readable, apart from the display faults above.
- **Claude's and Gemini's physics, when the file ran, passed every edge case tested.** The physics
  failures here are ChatGPT's. Gemini's failures are files that do not run.

## 5. Our contributions

1. **Augmented simulation on the original printed figure.** Living Physics finds each part in the
   student's photo or scan, cuts it out (SAM 2.1), fills the gap and moves the printed part itself.
   Rays, currents and force arrows are drawn on the print. No AI file did this for a page photo (§2.0).
2. **Printed figure → live simulation with no code written per figure.** One tested engine per
   domain (MNA circuits, ray optics, exact mechanics) is driven by the figure's reading. Every
   figure gets the same verified physics.
3. **Unprinted values come from the drawing, not from a guess,** and every value carries its source:
   read, measured or assumed.
4. **Repeatable:** the same image gives the same output (13/13), so a teacher can build a lesson on it.
5. **Verifiable:** KCL and power residuals from the general solver, energy drift in mechanics, and an
   automated test suite.
6. **Correctable:** a misread value is one edit in the editor, and the solver re-runs exactly. With an
   AI the only option is to ask again and get a different program.
7. **Local and private:** detection, OCR and solving all run on the laptop.

## 6. "Why didn't you just use AI?": answers for the viva

**"AI can also make an interactive simulation, so what's new?"**
> Look at what the student gets. The AI draws a new cartoon, and in our test 26 of 27 working AI
> files did. Living Physics brings the student's own printed figure to life: the block in the book
> photo slides down the book's slope, and the current flows along the printed wires. The student
> learns from the same figure the teacher explains and the exam prints, and a redraw can't quietly
> change the problem. The AIs' redraws used 30° where the book shows about 24°.

**"ChatGPT can make this simulation."**
> It can make *a* simulation, and at the printed values its numbers were right. But it writes a
> new untested program every time. In our test, ChatGPT's incline let a resting block slide uphill
> and create energy, and its lens check said PASS while the formula failed. A student cannot find
> these bugs. Our engine is the same tested code for every figure.

**"Then use the best AI, Claude or Gemini."**
> Two of nine Gemini files never ran, and for figures with an unprinted value the AIs gave different
> answers. Which AI is "best" also changes from version to version. The point is not which model wins
> this month. A one-off program can't be verified, and a tested engine can.

**"Your system reads worse than the AIs."**
> Yes, 3 of 6 against 6 of 6 for ChatGPT. Reading is the replaceable part. Every value we can't
> read is shown as *assumed*, and one edit fixes it. What can't be replaced is a solver that gives
> the right physics in every case and the same answer every time. An AI reader could be added as one
> more input. The engine would still be the judge.

**"AI will get better, so your system will be obsolete."**
> Better AI reading makes our system better, because reading is a plug-in. A bigger model does not
> make a one-off program verified, repeatable, offline or private.

**"Why not just use AI to write the simulation code once and keep it?"**
> That is what Living Physics is: one engine, written once, tested, and reused for every figure. The
> AI approach writes a new program per figure. This test produced 30 programs and 13,333 lines for 11 figures.

---

## 7. Caveats

- **Original-figure view:** I captured 4 of the 13 figures live in the app. The other 9 count
  because they passed the same reconstruction check that turns on the live view. The prompt asked
  the AIs to redraw the figure, not to animate the original (see the fairness note in §2.0).
- **Small sample:** 8 fully scored figures, 30 AI files, 2 kinds of edge case. Read the counts as
  examples, not rates.
- **One chat per figure per AI.** AI repeatability was not measured (no repeated chats). The
  disagreement in §2.3 is *between* AIs, not within one.
- **Missing files:** Claude has no file for F5. Gemini has none for F8 or the Question 3 circuit. ChatGPT
  has none for the Fig. 3 projectile.
- **Living Physics' edge cases** were checked through its automated tests, not by moving sliders
  in the app. Its "physics right" row means its solver ran and passed its own invariant checks on
  the values it read.
- **"As drawn" references** for F4–F6 come from Living Physics' own geometry measurement (checked
  by hand for F4: incline 30.2° in the photo minus a 6.5° floor tilt). The F5 value (92.4 cm) scales
  the drawing by the printed 50 cm.
- **Model versions** were not recorded. Record them before quoting the numbers.
- AI timing was not measured. File times are download times.

## 8. Reproduce

```powershell
.venv\Scripts\python.exe docs\ai-sim-benchmark\run_system.py "C:\Users\saher\Downloads\Responses from AI" run1
.venv\Scripts\python.exe docs\ai-sim-benchmark\make_charts.py
```

To repeat the edge-case tests, open an AI file in a browser and:

- **Lens:** set the object distance equal to f.
- **Incline:** set μ (static μ, if the page has it) to 0.8 at 30°, then press Play.
