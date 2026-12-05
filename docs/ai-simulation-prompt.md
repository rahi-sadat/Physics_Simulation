# Prompt for the AI-generated simulation test

Use this to test whether ChatGPT, Claude and Gemini can produce what Living Physics
produces from a textbook figure. Run **two prompts** per figure, each in a new chat:

- **Plain prompt.** What a student would really type. This measures what students get.
- **Full prompt.** Spells out everything Living Physics does. This gives the AI its
  best chance, so if it still fails, the failure is not because of a weak prompt.

Paste the image first, then the prompt, unchanged. Record the model name, date and
time taken, and how many follow-up messages it needed to get working code.

## Plain prompt

```
Make an interactive simulation of this figure.
```

## Full prompt

```
You are given a photo or scan of a physics figure from a school textbook (circuits, ray optics or mechanics). Turn THIS figure into an interactive simulation. Work in four steps and follow every rule.

STEP 1 - READ THE FIGURE (before writing any code)
- Say which domain it is: circuit, optics or mechanics.
- Make a table of every component and quantity in the figure: label (e.g. R1, E, f, u, m, θ), value, unit, and status.
- Status must be one of: "read" (printed clearly in the figure), "inferred" (follows from something printed, say from what), or "assumed" (not printed or unreadable; give the value you used and say it is a guess).
- Use values exactly as printed. Never invent a value without marking it "assumed".
- Circuits: list every connection as a netlist. Name the nodes (n0 = ground, n1, n2, ...) and give each component's two nodes. For a cell or battery, give the + terminal node first.

STEP 2 - SOLVE IT
- Circuits: solve with nodal analysis. Give every node voltage, the current through every component (with direction), the power of every component, the equivalent resistance seen by the source, and the total current.
- Optics: state the sign convention you use (New Cartesian). Give object distance, focal length (signed), image distance, magnification, and whether the image is real or virtual, upright or inverted, and enlarged or diminished.
- Mechanics: give the equations of motion and the results asked for (acceleration, tension, period, range, speed, etc.).
- If a question is printed with the figure, answer it.
- Show the worked solution step by step.

STEP 3 - BUILD THE SIMULATION
Write ONE self-contained HTML file (HTML, CSS and JavaScript only, no external libraries, no internet needed) that:
- Draws the figure with the same layout, labels and values as the printed figure.
- Has a slider or number box for every value in the Step 1 table. When any value changes, the drawing, all results and the worked solution update immediately.
- Circuits: animates current flow (direction and speed follow the current); shows node voltages and branch currents on the drawing.
- Optics: lets the student drag the object; draws the three principal rays and the image; handles the object at the focus and inside the focus correctly.
- Mechanics: integrates the equations of motion in time (play, pause, reset); draws force arrows; shows kinetic, potential and total energy.
- Shows a live "checks" panel:
  - circuits: largest net current at any node (Kirchhoff's current law) and total source power minus total dissipated power;
  - optics: whether the lens/mirror formula holds for the drawn image;
  - mechanics: how much the total energy drifts during the motion.
- Has an "Explore" graph: choose any input value and any result, plot the result across the input's range, and mark the current figure as a point on the curve.
- Has a "Predict first" mode: before showing the result, the student enters a prediction, then sees the real answer and how close they were.
- Shows the Step 1 table with "assumed" values highlighted, so the student knows what to check.

STEP 4 - MACHINE-READABLE SUMMARY
After the HTML, output this JSON block filled in with the values of the figure as printed (not after any slider change):

{
  "domain": "circuit | optics | mechanics",
  "readings": [ {"label": "", "value": 0, "unit": "", "status": "read | inferred | assumed"} ],
  "netlist": [ {"id": "R1", "type": "resistor | cell | capacitor | switch | bulb | ammeter | voltmeter", "value": 0, "unit": "", "nodes": ["n1", "n2"]} ],
  "results": { "<quantity name>": {"value": 0, "unit": ""} },
  "sign_convention": "",
  "question_answer": ""
}

Use "netlist": [] for optics and mechanics. Use plain numbers in SI or the figure's units, and say which in "unit".
```

## Checking each answer

For each figure and model, record:

| Check | How |
|---|---|
| Code runs | Open the HTML file in a browser. Note any errors and how many follow-ups it took to work. |
| Reading matches the figure | Compare the `readings` and `netlist` in the JSON with the figure. Count wrong values, wrong wires and invented values that are not marked "assumed". |
| Numbers are right at the figure's values | Compare `results` with Living Physics' solver (and the book's printed answer where there is one). |
| Simulation agrees with its own JSON | Read the numbers the page shows at its starting values. |
| Physics stays right when values change | Move two or three sliders and compare the page with Living Physics at the same values. |
| Edge cases | Optics: object exactly at f and inside f. Circuits: a resistor set to 0, a switch opened. Mechanics: angle 0° and 90°. |
| Checks panel is honest | Does it show a real check, or a hard-coded ✓? Break a value and see whether it changes. |
| Repeatable | Repeat the full prompt in a new chat for a few figures. Same reading, same numbers, same features? |
| Cost to the student | Time taken, internet needed, follow-up messages needed. |

Use the same figures as the answer benchmark (circuits, optics and mechanics, including phone
photos), so the two results can be put side by side.
