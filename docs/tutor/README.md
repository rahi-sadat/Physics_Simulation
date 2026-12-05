# Ask panel (tutor)

The circuit, mechanics and optics labs have an optional **Ask** button. A student types a
question and gets a short answer that uses the scene on screen: the values read from their
figure (or edited by hand) and the solver's results (currents and powers; forces, energies
and periods; image distance and magnification). The model never reads
the image itself; it gets the solved numbers, so answers match the simulation.

The button only appears when a model can answer. Without one, the lab works as before.

## Run it locally (free, offline)

1. Install Ollama from <https://ollama.com/download>.
2. Pull a small model:

   ```powershell
   ollama pull qwen2.5:3b
   ```

3. Start the app as usual. The **Ask** button appears in each lab within 30 seconds.

`qwen2.5:3b` is the default because it fits beside the figure reader on a 6 GB laptop GPU.
`qwen2.5:7b` gives better answers if the machine has room; `gemma3:4b` is worth comparing
for Bangla.

## Settings

Defaults live in `backend/tutor/settings.py`. Override them in `config.local.yaml`:

```yaml
tutor:
  model: qwen2.5:7b
  questions_per_minute: 6   # per device
  questions_per_day: 100    # per device
  concurrency: 1            # answers generated at the same time
  max_queue: 20             # students waiting before "busy"
```

or with environment variables: `TUTOR_ENABLED`, `TUTOR_PROVIDER`, `TUTOR_URL`,
`TUTOR_MODEL`, `TUTOR_API_KEY`.

## Use a hosted API instead

Any OpenAI-compatible chat API works (OpenAI, Groq, OpenRouter, Gemini's compatible
endpoint, vLLM, LM Studio):

```powershell
$env:TUTOR_PROVIDER = "openai"
$env:TUTOR_URL = "https://api.openai.com/v1"
$env:TUTOR_MODEL = "<a small, cheap model from that provider>"
$env:TUTOR_API_KEY = "<your key>"
```

Keep the key in the environment, never in a tracked file.

## How it works

- `frontend/src/tutor/ask-panel.ts` is the shared panel. Each lab gives it an `AskSource`:
  its domain, whether a scene is loaded, and a facts builder.
- Facts: `circuit-context.ts` (through the read-only getter `main.ts` registers in
  `lab-bridge.ts`), `mechanics-context.ts` (the workspace's `window.mechanicsWorkspace`
  inspector) and `optics-context.ts` (the optics page's readout, sliders and worked formula).
- Entries: `lab-entry.ts` is loaded by `lab.html` and follows the circuit/mechanics switch;
  `optics-entry.ts` is built to the fixed name `/assets/tutor-optics.js`, which the static
  `public/optics/index.html` loads. (Under `npm run dev` the optics panel is absent; it is
  there in the built app.)
- `answer-format.ts` shows the model's math as fractions, powers and symbols when it
  answers in LaTeX anyway.
- `POST /api/ask` (`backend/tutor/router.py`) queues the question, applies per-device
  limits, reuses cached answers for repeated first questions, and streams the reply as
  newline-delimited JSON.
- `backend/tutor/prompt.py` holds the tutor's instructions: use only the simulation's
  numbers, hint first, 2–4 sentences, answer in English or Bangla.

## Adding another lab

Write a facts builder for the lab, wrap it in an `AskSource`, and mount the panel with
`mountAskPanel` from that lab's entry script. Add the domain's title, placeholder and
suggested questions to `DOMAIN` in `ask-panel.ts`, and its name to `DOMAIN_NAMES` in
`backend/tutor/prompt.py`.
