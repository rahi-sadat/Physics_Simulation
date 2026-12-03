# Sharing Living Physics on the internet

## From your own computer (free): Cloudflare Tunnel

The app runs on your PC; Cloudflare gives it a public https address. Nothing is
installed: `cloudflared.exe` is one file from Cloudflare's GitHub releases
(`cloudflared-windows-amd64.exe`), for example in `E:\tools\cloudflared\`.

Start the public copy of the app (public mode, port 7860):

```powershell
$env:PHYSICS_PUBLIC = '1'; & '.\.venv\Scripts\python.exe' manage.py serve --port 7860
```

Then open the tunnel in a second terminal and share the `https://….trycloudflare.com`
address it prints:

```powershell
& 'E:\tools\cloudflared\cloudflared.exe' tunnel --no-autoupdate --protocol http2 --url http://127.0.0.1:7860
```

- `--protocol http2` is needed on networks that block QUIC (UDP).
- The site is online only while the computer and both terminals run.
- A quick tunnel gets a new address every time it starts. A fixed address needs a
  (free) Cloudflare account and a domain: a *named tunnel*.
- Your own copy on port 8000 stays private; visitors only reach the public copy.

On a phone, visitors tap **Upload a page** and take a photo or pick one. On a
computer, **Use your phone camera** shows a QR code that opens the same public address.

## Public mode

`PHYSICS_PUBLIC=1`:

- every visitor can use the app (the local-only LAN guard is off);
- `/api/corrections`, the one endpoint that writes student data to disk, is refused;
- uploads stay in memory and expire after an hour, rate limits and size limits apply.

Lessons are stored in each visitor's own browser, never on the server.

## Anywhere else: the Docker image

`Dockerfile` builds the frontend and the server as one image (public mode, port 7860),
for any container host or a server of your own.

```powershell
docker build -t living-physics .
```

```powershell
docker run --rm -p 7860:7860 living-physics
```

The first build takes about 13 minutes and the image is about 3.8 GB.
`--build-arg TORCH=cuda --build-arg SAM2=1` builds for an NVIDIA GPU; add `--gpus all`
to `docker run` on a machine with the NVIDIA Container Toolkit.

## Licences

The detectors are Ultralytics YOLO models (AGPL-3.0). Offering them as a public web
service means the service's source must be available to its users under the AGPL (a
public GitHub repository does this), or an Ultralytics Enterprise licence is needed.
See `models/NOTICE.md`.
