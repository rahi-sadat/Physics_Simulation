# SPDX-License-Identifier: AGPL-3.0-only
"""Build the mixed (synthetic + real) YOLO training lists for the mechanics detector.

1. Re-box an older synthetic set to the current annotation convention (lossless: its
   canonical JSON keeps the exact ink boxes) -> <older>-rebox.
2. Split the real CVAT images into train / val / test (stratified by system; the test
   images are never trained on or used for early stopping).
3. Write train.txt / val.txt / test.txt + data.yaml. Real training images are repeated
   so they are not drowned by synthetic ones.

    python tools/build_mixed_training.py
"""

import argparse
import json
from pathlib import Path
import random
import shutil

import yaml

ROOT = Path(__file__).resolve().parents[1]
import sys  # noqa: E402

sys.path.insert(0, str(ROOT))
from backend.tools.mechanics.common import NAMES, yolo_line  # noqa: E402
from backend.tools.mechanics.synth.page import PAD, finalise  # noqa: E402


def rebox(src, dst):
    """Rewrite labels of an older synthetic set with the current finalise() convention."""
    if dst.exists():
        return dst
    for split in ("train", "val"):
        (dst / "images" / split).mkdir(parents=True)
        (dst / "labels" / split).mkdir(parents=True)
    for ann_path in sorted((src / "annotations").glob("*.json")):
        ann = json.loads(ann_path.read_text(encoding="utf-8"))
        W, H = ann["width"], ann["height"]
        lines = []
        for o in ann["objects"]:
            x0, y0, x1, y1 = o["bbox_xyxy"]
            raw = [x0 + PAD, y0 + PAD, x1 - PAD, y1 - PAD]  # undo the old padding
            if raw[2] <= raw[0]:
                raw[0] = raw[2] = (x0 + x1) / 2
            if raw[3] <= raw[1]:
                raw[1] = raw[3] = (y0 + y1) / 2
            box = finalise(raw, W, H, o["cls"])
            lines.append(yolo_line(o["cls"], box, W, H))
        rel = Path(ann["image"])
        shutil.copyfile(src / rel, dst / rel)
        (dst / "labels" / rel.parent.name / (rel.stem + ".txt")).write_text("\n".join(lines) + "\n", encoding="utf-8")
    return dst


def system_of(name):
    n = name.lower()
    if "pulley" in n:
        return "pulley"
    if "pendulum" in n or "pendul" in n:
        return "pendulum"
    if "incline" in n or "wedge" in n or "slope" in n or "inclined" in n:
        return "incline"
    if "project" in n or "launch" in n or "jet" in n or "cliff" in n:
        return "projectile"
    return "other"


def split_real(real, seed, n_val, n_test):
    """Move images/labels of the real set into images/{train,val,test} (idempotent)."""
    flat = real / "images" / "val"
    if (real / "images" / "test").exists():
        return {s: sorted((real / "images" / s).iterdir()) for s in ("train", "val", "test")}
    files = sorted(flat.iterdir())
    # Unnamed (ChatGPT ...) images: classify by their labels' dominant objects.
    groups = {}
    for f in files:
        sysname = system_of(f.name)
        if sysname == "other":
            ids = {int(l.split()[0]) for l in (real / "labels" / "val" / (f.stem + ".txt")).read_text().split("\n") if l.strip()}
            names = {NAMES[i] for i in ids}
            sysname = ("pulley" if "pulley" in names else "pendulum" if "bob" in names
                       else "incline" if "incline" in names else "projectile")
        groups.setdefault(sysname, []).append(f)
    rng = random.Random(seed)
    plan = {"train": [], "val": [], "test": []}
    total = len(files)
    for sysname, fs in sorted(groups.items()):
        rng.shuffle(fs)
        t = max(1, round(len(fs) * n_test / total))
        v = max(1, round(len(fs) * n_val / total)) if len(fs) > 3 else 0
        plan["test"] += fs[:t]
        plan["val"] += fs[t:t + v]
        plan["train"] += fs[t + v:]
    for split, fs in plan.items():
        (real / "images" / split).mkdir(exist_ok=True)
        (real / "labels" / split).mkdir(exist_ok=True)
        for f in fs:
            if split != "val":
                shutil.move(str(f), real / "images" / split / f.name)
                shutil.move(str(real / "labels" / "val" / (f.stem + ".txt")), real / "labels" / split / (f.stem + ".txt"))
    for cache in real.glob("labels/*.cache"):
        cache.unlink()
    (real / "split.json").write_text(json.dumps({s: sorted(p.name for p in fs) for s, fs in plan.items()},
                                                indent=2, ensure_ascii=False), encoding="utf-8")
    return {s: sorted((real / "images" / s).iterdir()) for s in ("train", "val", "test")}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--synthetic", nargs="+", default=["data/generated_mechanics/mech-synth-v2-20261120",
                                                      "data/generated_mechanics/mech-synth-v3-20261120"])
    p.add_argument("--rebox", nargs="*", default=["data/generated_mechanics/mech-synth-v2-20261120"])
    p.add_argument("--real", default="data/real_pool/mechanics_cvat60")
    p.add_argument("--out", default=".cache/mech-train-v3/data")
    p.add_argument("--real-repeat", type=int, default=5)
    p.add_argument("--synthetic-val", type=int, default=40)
    p.add_argument("--seed", type=int, default=7)
    a = p.parse_args()
    out = ROOT / a.out
    out.mkdir(parents=True, exist_ok=True)
    synth_dirs = []
    for d in a.synthetic:
        src = ROOT / d
        synth_dirs.append(rebox(src, src.with_name(src.name + "-rebox")) if d in a.rebox else src)
    real = split_real(ROOT / a.real, a.seed, n_val=8, n_test=12)
    synth = [p for d in synth_dirs for s in ("train", "val") for p in sorted((d / "images" / s).iterdir())]
    rng = random.Random(a.seed)
    rng.shuffle(synth)
    syn_val, syn_train = synth[: a.synthetic_val], synth[a.synthetic_val:]
    train = [str(p) for p in syn_train] + [str(p) for p in real["train"]] * a.real_repeat
    rng.shuffle(train)
    val = [str(p) for p in real["val"]] + [str(p) for p in syn_val]
    test = [str(p) for p in real["test"]]
    for name, rows in (("train", train), ("val", val), ("test", test)):
        (out / f"{name}.txt").write_text("\n".join(rows) + "\n", encoding="utf-8")
    (out / "data.yaml").write_text(yaml.safe_dump({"path": str(out), "train": "train.txt", "val": "val.txt",
                                                   "test": "test.txt", "names": dict(enumerate(NAMES))}),
                                   encoding="utf-8")
    summary = dict(synthetic_sets=[str(d) for d in synth_dirs], synthetic_train=len(syn_train),
                   synthetic_val=len(syn_val), real_train=len(real["train"]), real_repeat=a.real_repeat,
                   real_val=len(real["val"]), real_test=len(real["test"]),
                   real_test_images=[p.name for p in real["test"]])
    (out / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({k: v for k, v in summary.items() if k != "real_test_images"}, indent=2))


if __name__ == "__main__":
    main()
