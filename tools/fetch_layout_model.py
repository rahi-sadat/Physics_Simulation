# SPDX-License-Identifier: AGPL-3.0-only
"""Install the pinned official ONNX layout model, explicitly and with SHA-256 verification."""

import argparse
import hashlib
from pathlib import Path
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
BASE = "https://huggingface.co/PaddlePaddle/PP-DocLayout_plus-L_onnx/resolve/feb74619326f634e0e883218598096a3733ad9f7/"
FILES = {
    "inference.onnx": (
        "pp-doclayout-plus-l.onnx",
        "77afb2caa74dd13240d087d2eced91d7fcd2caebd16006a0a66162fc8707ff0e",
    ),
    "inference.yml": (
        "pp-doclayout-plus-l.yml",
        "d60f782a16f96afb27e8280399899a94c3e9ffc694ffb2f913ea00af1c522f1e",
    ),
}


def fetch(directory):
    directory.mkdir(parents=True, exist_ok=True)
    for remote, (name, expected) in FILES.items():
        target = directory / name
        if target.is_file() and hashlib.sha256(target.read_bytes()).hexdigest() == expected:
            print(f"Verified {target}")
            continue
        temporary = target.with_suffix(target.suffix + ".download")
        try:
            with (
                urllib.request.urlopen(BASE + remote, timeout=120) as source,
                temporary.open("wb") as sink,
            ):
                while block := source.read(1024 * 1024):
                    sink.write(block)
            with temporary.open("rb") as source:
                digest = hashlib.file_digest(source, "sha256").hexdigest()
            if digest != expected:
                raise ValueError(f"SHA-256 mismatch for {remote}: {digest}")
            temporary.replace(target)
        finally:
            temporary.unlink(missing_ok=True)
        print(f"Installed {target}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "models/layout")
    fetch(parser.parse_args().out)
