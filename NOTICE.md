# Notices

Living Physics
Copyright (C) 2026 Rahi Sadat Ruhan and Md. Torikul Islam

The source code in this repository is free software: you can redistribute it
and/or modify it under the terms of the GNU Affero General Public License,
version 3, as published by the Free Software Foundation. The full text is in
[LICENSE.txt](LICENSE.txt). The program is distributed WITHOUT ANY WARRANTY.

The project uses AGPL-3.0 because its detectors are trained with and loaded
through Ultralytics YOLO, which is itself released under AGPL-3.0.

## What the licence does not cover

The AGPL-3.0 grant above covers the code and the documentation written by the
authors. It does not cover the items below, which keep their own terms.

| Item | Where | Terms |
| --- | --- | --- |
| Model weights from other projects (RapidOCR, PaddleOCR, EasyOCR, PP-DocLayout, SAM 2.1, Ultralytics base weights) | `models/` | Their upstream licences, listed in [models/NOTICE.md](models/NOTICE.md) and copied in `models/licenses/` |
| Fonts (Noto Sans Bengali, Geist Mono, Instrument Serif, Manrope) | `frontend/public/fonts/` | SIL Open Font License 1.1, [OFL.txt](frontend/public/fonts/OFL.txt) |
| Figures taken from published textbooks (NCERT, NCTB and others) | listed in [docs/ASSET_SOURCES.md](docs/ASSET_SOURCES.md) | Copyright of their publishers. They are included only as test inputs and examples and are not licensed by this project. |
| Public training datasets (AITEE, CGHD, Roboflow projects) | not stored in this repository | Their own licences, listed in [docs/dataset_sources.md](docs/dataset_sources.md) |
| A locally run language model for the Ask panel (default `qwen2.5:3b` via Ollama) | not stored in this repository | Its own licence; the user downloads it separately |

Images and diagrams that the authors drew, generated or photographed
themselves are released under the Creative Commons Attribution 4.0
International licence (CC BY 4.0). [docs/ASSET_SOURCES.md](docs/ASSET_SOURCES.md)
lists which files these are.
