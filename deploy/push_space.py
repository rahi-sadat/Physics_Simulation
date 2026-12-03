"""Upload this checkout to a Hugging Face Docker Space (creating it if needed).

    python deploy/push_space.py rahi088/living-physics

Needs `huggingface_hub` and a signed-in token with write access (`hf auth login`).
Only what the image needs is uploaded: sources, runtime models, the Dockerfile.
The Space then builds the image itself (see docs/deploy.md).
"""

import sys
from pathlib import Path

from huggingface_hub import HfApi

ROOT = Path(__file__).resolve().parents[1]

ALLOW = [
    "Dockerfile",
    ".dockerignore",
    "requirements.txt",
    "manage.py",
    "pyproject.toml",
    "config.example.yaml",
    "fixtures/rc_charge.json",
    "docs/mechanics/schema.json",
    "backend/**",
    "frontend/**",
    "models/**",
]
IGNORE = [
    "**/__pycache__/**",
    "**/*.pyc",
    "backend/tests/**",
    "frontend/node_modules/**",
    "frontend/dist/**",
    "frontend/dist-player/**",
    "frontend/tests/**",
    "frontend/browser-tests/**",
    "frontend/test-results/**",
    "frontend/playwright-report/**",
    # training-only checkpoints, and SAM 2 (off on free CPU hardware)
    "models/*-synthetic-*.pt",
    "models/yolo26n.pt",
    "models/yolo26s.pt",
    "models/sam2/**",
]


def main(space: str, private: bool = False):
    api = HfApi()
    user = api.whoami()["name"]
    print(f"signed in as {user}")
    api.create_repo(space, repo_type="space", space_sdk="docker", private=private, exist_ok=True)
    api.upload_file(
        path_or_fileobj=str(ROOT / "deploy/hf-space/README.md"),
        path_in_repo="README.md",
        repo_id=space,
        repo_type="space",
        commit_message="Space card",
    )
    info = api.upload_folder(
        folder_path=str(ROOT),
        repo_id=space,
        repo_type="space",
        allow_patterns=ALLOW,
        ignore_patterns=IGNORE,
        delete_patterns=["backend/**", "frontend/**", "models/**"],
        commit_message="Deploy Living Physics",
    )
    print(info)
    print(f"https://huggingface.co/spaces/{space}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    main(sys.argv[1], private="--private" in sys.argv)
