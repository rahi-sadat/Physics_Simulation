# Contributing

Thank you for helping. Bug reports, figures that fail, new figure types and
translations are all welcome.

## Reporting a problem

Open an issue and include:

- the figure or page, if you are allowed to share it (do not upload pages from a
  textbook you do not have the right to share; describe the figure instead);
- what you expected and what the app showed;
- your operating system and the output of `manage.py doctor`.

## Changing the code

1. Fork the repository and create a branch from `main`.
2. Set up with `run.ps1` (Windows) or Docker, as described in the README.
3. Run the backend and frontend tests before opening a pull request:

   ```powershell
   .\.venv\Scripts\python.exe -m pytest backend/tests
   ```

   ```powershell
   cd frontend; npm run test:all
   ```

4. Keep each pull request to one change and explain why it is needed.

## Images and data

Only add images you made yourself, or images whose licence allows
redistribution, and record each one in [docs/ASSET_SOURCES.md](docs/ASSET_SOURCES.md).
Contributions are accepted under the project's licence (AGPL-3.0 for code,
CC BY 4.0 for images and diagrams).
