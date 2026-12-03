# Deploying Living Physics (Hugging Face Space, GPU)

The app ships as one Docker image (`Dockerfile`): the built frontend and the FastAPI
server with the detectors, RapidOCR and SAM 2. It runs on CPU and uses an NVIDIA GPU
when one is present; in practice the GPU mostly speeds up SAM 2 segmentation in optics
(YOLO and RapidOCR are already fast on CPU).

## One-time setup

1. **Create the Space.** On huggingface.co: New Space, SDK **Docker**, blank template.
   Hugging Face's docs say a new Docker Space needs a paid plan (PRO is $9 a month).
2. **Choose hardware.** Space → Settings → Hardware:

   | Hardware | GPU memory | Price |
   | --- | --- | --- |
   | CPU basic | none | free (2 vCPU, 16 GB RAM) |
   | Nvidia T4 small | 16 GB | $0.40 / hour |
   | Nvidia T4 medium | 16 GB | $0.60 / hour |
   | 1× Nvidia L4 | 24 GB | $0.80 / hour |

   T4 small is plenty. Prices are from huggingface.co/docs/hub/spaces-gpus (Dec 2026).
3. **Set a sleep time** (Settings → Sleep time), e.g. 15 minutes. A GPU Space is billed
   every minute it runs, whether or not anyone uses it; asleep it costs nothing and
   wakes for the next visitor (the first request then waits for start-up). Left
   always on, a T4 small costs about $288 a month.
4. **Connect GitHub.** In the GitHub repository → Settings → Secrets and variables →
   Actions, add the secret `HF_TOKEN` (a Hugging Face *write* token) and the variable
   `HF_SPACE` (e.g. `your-name/living-physics`).

ZeroGPU (free GPU time) only works with Gradio Spaces, not with this FastAPI app.

## How updates reach the website

The site does not change while you edit code. It updates when you deploy:

```powershell
git push origin main:deploy
```

The workflow `.github/workflows/deploy-hf-space.yml` copies only what the image needs
(source, runtime models, the Dockerfile) to the Space, and the Space rebuilds. The first
build takes about 10–15 minutes (PyTorch is large); later builds reuse cached layers.
Day-to-day pushes to `main` (yours and your partner's) never deploy by themselves.
To deploy by hand: Actions → *Deploy to Hugging Face Space* → Run workflow.

## Public mode

The image sets `PHYSICS_PUBLIC=1`:

- every visitor can use the app (the local-only LAN guard is off);
- `/api/corrections`, the one endpoint that writes student data to disk, is refused;
- uploads stay in memory and expire after an hour, rate limits and size limits apply.

Lessons are stored in each visitor's own browser, never on the server.

## Run the image locally

```powershell
docker build -t living-physics .
```

```powershell
docker run --rm -p 7860:7860 living-physics
```

Add `--gpus all` on a machine with an NVIDIA GPU and the NVIDIA Container Toolkit.
`--build-arg TORCH=cpu` builds a smaller CPU-only image; `--build-arg SAM2=0` leaves
SAM 2 out (optics then uses classical segmentation).

## Licences

The detectors are Ultralytics YOLO models (AGPL-3.0). Offering them as a public web
service means the service's source must be available to its users under the AGPL (a
public GitHub repository does this), or an Ultralytics Enterprise licence is needed.
See `models/NOTICE.md`.
