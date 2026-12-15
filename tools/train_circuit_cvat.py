# SPDX-License-Identifier: AGPL-3.0-only
"""Fine-tune a separate circuit candidate on an audited, reviewed CVAT train/val split."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import time

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("YOLO_CONFIG_DIR", str(ROOT / ".cache/ultralytics"))
os.environ.setdefault("YOLO_OFFLINE", "true")
os.environ.setdefault("WANDB_MODE", "disabled")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--weights", type=Path, default=ROOT / "models/v2_original.pt")
    parser.add_argument("--project", type=Path, required=True)
    parser.add_argument("--name", default="v2_finetune_960")
    parser.add_argument("--epochs", type=int, default=50)
    parser.add_argument("--patience", type=int, default=12)
    parser.add_argument("--imgsz", type=int, default=960)
    parser.add_argument("--batch", type=int, default=2)
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument("--device", default="cpu")
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args()
    data = args.data.resolve()
    manifest = json.loads((data.parent / "manifest.json").read_text(encoding="utf-8"))
    if not manifest.get("human_completeness_review"):
        parser.error("Owner annotation-completeness confirmation is required")
    records = manifest["records"]
    for key in ("sha256", "group"):
        train = {r[key] for r in records if r["split"] == "train"}
        val = {r[key] for r in records if r["split"] == "val"}
        if train & val or not train or not val:
            parser.error("Training/validation isolation failed")
    for row in records:
        path = data.parent / "images" / row["split"] / row["name"]
        if hashlib.sha256(path.read_bytes()).hexdigest() != row["sha256"]:
            parser.error("Prepared image integrity failed")
        label = data.parent / "labels" / row["split"] / (Path(row["name"]).stem + ".txt")
        if hashlib.sha256(label.read_bytes()).hexdigest() != row.get("label_sha256"):
            parser.error("Prepared label integrity failed")
    import torch

    torch.set_num_threads(args.threads)
    torch.set_num_interop_threads(1)
    from ultralytics import YOLO
    from backend.tools.eval_detector import evaluate

    args.project.mkdir(parents=True, exist_ok=True)
    names = dict(enumerate(manifest["names"]))
    baseline_file = args.project / "baseline_validation.json"
    if not baseline_file.exists():
        print("Measuring the original circuit model on the validation split...", flush=True)
        baseline = evaluate(
            YOLO(str(args.weights)),
            data.parent / "images/val",
            data.parent / "labels/val",
            args.imgsz,
            names,
        )
        baseline["split"] = "CVAT validation; not independent frozen-test accuracy"
        baseline_file.write_text(json.dumps(baseline, indent=2), encoding="utf-8")
        print(f"Baseline validation mAP50={baseline['mAP50']:.4f}", flush=True)
    start = time.perf_counter()
    checkpoint = args.project / args.name / "weights/last.pt" if args.resume else args.weights
    model = YOLO(str(checkpoint))
    model.train(
        data=str(data),
        epochs=args.epochs,
        patience=args.patience,
        imgsz=args.imgsz,
        batch=args.batch,
        device=args.device,
        workers=0,
        project=str(args.project.resolve()),
        name=args.name,
        resume=args.resume,
        exist_ok=False,
        seed=42,
        deterministic=True,
        optimizer="AdamW",
        lr0=0.0005,
        lrf=0.05,
        cos_lr=True,
        warmup_epochs=3,
        freeze=0,
        amp=False,
        cache=False,
        plots=True,
        save=True,
        save_period=5,
        hsv_h=0,
        hsv_s=0,
        hsv_v=0.10,
        degrees=3,
        translate=0.05,
        scale=0.2,
        fliplr=0,
        flipud=0,
        mosaic=0.25,
        close_mosaic=10,
        mixup=0,
        cutmix=0,
    )
    directory = Path(model.trainer.save_dir)
    best = directory / "weights/best.pt"
    candidate = evaluate(
        YOLO(str(best)), data.parent / "images/val", data.parent / "labels/val", args.imgsz, names
    )
    candidate["split"] = (
        "CVAT validation used for checkpoint selection; not independent test accuracy"
    )
    (directory / "candidate_validation.json").write_text(
        json.dumps(candidate, indent=2), encoding="utf-8"
    )
    baseline = json.loads(baseline_file.read_text(encoding="utf-8"))
    summary = dict(
        best=str(best.resolve()),
        last=str((directory / "weights/last.pt").resolve()),
        training_seconds=time.perf_counter() - start,
        epochs_completed=sum(1 for _ in (directory / "results.csv").open(encoding="utf-8")) - 1,
        baseline_mAP50=baseline["mAP50"],
        candidate_mAP50=candidate["mAP50"],
        baseline_mAP50_95=baseline["mAP50_95"],
        candidate_mAP50_95=candidate["mAP50_95"],
        names=manifest["names"],
        evaluation_note=manifest["evaluation_note"],
        runtime_model_changed=False,
        independent_test_metrics=None,
        best_sha256=hashlib.sha256(best.read_bytes()).hexdigest(),
    )
    (directory / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    report = f"# Circuit CVAT fine-tuning\n\nSource: {manifest['task_url']}\n\n"
    report += f"{manifest['images']} images, {manifest['boxes']} boxes; {manifest['split_counts']}. Owner confirmed annotation completeness. Rotated rectangles were enclosed in axis-aligned boxes.\n\n"
    report += f"{manifest['evaluation_note']}\n\n"
    report += "|Class|Validation boxes|Original recall|Candidate recall|Original AP50|Candidate AP50|\n|---|---:|---:|---:|---:|---:|\n"
    for name in manifest["names"]:
        b, c = baseline["classes"][name], candidate["classes"][name]
        if c["gold"]:
            report += f"|{name}|{c['gold']}|{b['recall_conf025']:.4f}|{c['recall_conf025']:.4f}|{b['AP50']:.4f}|{c['AP50']:.4f}|\n"
        else:
            report += f"|{name}|0|N/A|N/A|N/A|N/A|\n"
    report += (
        "\n```json\n"
        + json.dumps(summary, indent=2)
        + "\n```\n\nTraining leaves the app's configured detector unchanged. "
        "This is a separately saved training candidate.\n"
    )
    (directory / "MODEL_CARD.md").write_text(report, encoding="utf-8")
    print(json.dumps(summary, indent=2), flush=True)


if __name__ == "__main__":
    main()
