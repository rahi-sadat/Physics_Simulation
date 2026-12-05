# Ask panel (tutor)

The circuit lab has an optional **Ask** button. A student types a question and gets a short
answer that uses the circuit on screen: the components and values read from their figure
(or edited by hand) and the solver's voltages, currents and powers. The model never reads
the image itself; it gets the solved numbers, so answers match the simulation.

The button only appears when a model can answer. Without one, the lab works as before.

## Run it locally (free, offline)

1. Install Ollama from <https://ollama.com/download>.
2. Pull a small model:

   ```powershell
   ollama pull qwen2.5:3b
   ```

3. Start the app as usual. The **Ask** button appears in the circuit lab within 30 seconds.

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

- `frontend/src/tutor/circuit-context.ts` turns the live circuit into short facts.
- `frontend/src/tutor/ask-panel.ts` is the panel; `lab.html` loads it as its own script.
- `POST /api/ask` (`backend/tutor/router.py`) queues the question, applies per-device
  limits, reuses cached answers for repeated first questions, and streams the reply as
  newline-delimited JSON.
- `backend/tutor/prompt.py` holds the tutor's instructions: use only the simulation's
  numbers, hint first, 2–4 sentences, answer in English or Bangla.

## Adding another lab

The backend is domain-neutral. A lab needs a getter registered in
`frontend/src/tutor/lab-bridge.ts` and a facts builder like `circuit-context.ts`, then the
panel sends `domain: "mechanics"` (or `"optics"`) with those facts.
