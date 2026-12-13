# Predict-first study: protocol, quiz and analysis

> This was the first pilot design (app versus a chat model, with classmates). For the
> student and teacher feedback forms, use [trial/README.md](trial/README.md).

A small pilot that turns the Predict feature into a measured contribution. It asks one
question: after ten minutes on the same problems, do students who **predict, then
observe, then explain** in Living Physics learn more than students who read a ChatGPT
explanation?

Everything needed is in this folder:

| File | What it is |
|---|---|
| `predict-first-study.md` | This protocol, the consent text and the quiz with its answer key |
| `responses_template.csv` | One row per participant; fill it in during the session |
| `analyze.py` | Scores the quiz, computes gains and writes `results.md` |

## Design

- **Participants:** 8–10 classmates who have not used the app. Record nothing that
  identifies them; use codes P01, P02, ...
- **Conditions,** assigned by coin flip or alternation in arrival order, so the two groups
  are about the same size:
  - **App (predict-first).** The student opens the four practice figures below in Living
    Physics. For each one they press **Predict**, sketch the curve, then drag the value
    and read the match score. They write one sentence explaining any mismatch.
  - **ChatGPT explanation.** The student pastes the same four practice problems into
    ChatGPT (or another chat model) and reads the explanations. They may ask follow-up
    questions.
- **Timing:** pre-quiz 8 minutes → 10 minutes of the condition → post-quiz 8 minutes.
  Use a timer. The post-quiz is the same quiz as the pre-quiz.
- **No help** from the experimenter during the quizzes. During the 10 minutes, answer only
  questions about how to use the tool.
- **Record** the chat model name and date shown in ChatGPT, and the app's commit
  (`git rev-parse --short HEAD`).

### Practice figures (used in both conditions)

1. A 12 V source driving 3 Ω in series with two 6 Ω resistors in parallel. Question:
   how does the main current change as one 6 Ω resistor is varied from 1 Ω to 20 Ω?
2. A cell with EMF 6 V and internal resistance 1 Ω driving a variable external resistor.
   Question: how does the terminal voltage change with the external resistance?
3. A convex lens, f = 10 cm, with the object moved from 5 cm to 40 cm. Question: where is
   the image, and how big is it?
4. A concave mirror, f = 10 cm, object moved from 5 cm to 40 cm. Same question.

App group: build figures 1–2 in the circuit Explore tab and 3–4 in the optics panel
(or upload any textbook figure of each kind and change its values).

### Consent text (read aloud, tick on the sheet)

> This is a ten-minute study for a student project about learning physics with software.
> You will answer a short quiz, use a tool for ten minutes, then answer the same quiz again.
> The quiz is not graded and is not shared with your teachers. We record only your answers
> under a code, not your name. You can stop at any time without giving a reason.

## Quiz (same before and after)

Ask students to write a number or choose an option, and to show no working.

1. A 12 V source drives a 3 Ω resistor in series with two 6 Ω resistors that are in
   parallel with each other. What is the current from the source?
2. In the circuit of Q1, one of the two 6 Ω resistors is removed. Does the current from the
   source **increase, decrease or stay the same**?
3. Two identical bulbs A and B are in series with a battery. A third identical bulb C is
   connected in parallel with B. Does bulb A become **brighter, dimmer or stay the same**?
4. A cell of EMF 6 V and internal resistance 1 Ω is connected to a 5 Ω resistor. What is
   the potential difference across the 5 Ω resistor?
5. An object is placed 15 cm from a convex lens of focal length 10 cm. Where is the image,
   and is it **real or virtual**, **upright or inverted**?
6. The object in Q5 is moved from 15 cm to 25 cm from the lens. Does the image move
   **towards or away from** the lens, and does it get **bigger or smaller**?
7. An object is placed 5 cm from a convex lens of focal length 10 cm. Describe the image
   (real/virtual, upright/inverted, magnified/diminished).
8. An object is placed 20 cm in front of a concave mirror of focal length 10 cm. Where is
   the image and how does its size compare with the object?
9. The length of a simple pendulum is made four times as long. What happens to its period?
10. A block slides down a frictionless incline at 30°. If its mass is doubled, what happens
    to its acceleration?

### Answer key (one mark each; all parts must be right)

| Q | Answer |
|---|---|
| 1 | 2 A (3 + 6∥6 = 6 Ω; 12/6) |
| 2 | decrease (total becomes 9 Ω, current 1.33 A) |
| 3 | brighter (total falls from 2R to 1.5R, so more current through A) |
| 4 | 5 V (I = 6/6 = 1 A; V = 1 × 5) |
| 5 | 30 cm on the other side; real, inverted |
| 6 | towards the lens; smaller (v falls from 30 to 16.7 cm) |
| 7 | virtual, upright, magnified (v = −10 cm, m = 2) |
| 8 | 20 cm in front of the mirror (at C); same size (and inverted, real) |
| 9 | doubles (T ∝ √L) |
| 10 | unchanged (a = g sin θ = 4.9 m/s², independent of mass) |

Q9 and Q10 are mechanics items that neither condition practises. They are a control: a
gain there would point to a testing effect rather than learning from the condition.

## Recording

Fill `responses_template.csv`, one row per participant: `participant`, `condition`
(`app` or `chat`), `pre_q1` … `pre_q10` and `post_q1` … `post_q10` as `1` (right) or `0`
(wrong), and an optional `notes` column. Mark the quizzes with the key above before
entering them, ideally with a second person checking a few.

## Analysis

```powershell
.venv\Scripts\python.exe docs\study\analyze.py docs\study\responses.csv
```

The script reports, per condition: mean pre and post score, mean raw gain, mean
normalised gain g = (post − pre) / (10 − pre), the gain on practised items (Q1–Q8) and
on the control items (Q9–Q10), and an exact Mann–Whitney test on the normalised gains.

## How to report it honestly

- With 8–10 students this is a **pilot**. Report the numbers, the spread and every
  individual gain; do not claim a significant difference unless the exact test supports
  it, and even then call it preliminary.
- Say what each group did, for how long, and which chat model was used, with its date.
- The claim this can support is about the **process**: a chat model hands over the answer;
  the app makes the student commit to a prediction, observe the result and explain the gap.
  The study measures whether that process changed post-quiz scores in this small group.
