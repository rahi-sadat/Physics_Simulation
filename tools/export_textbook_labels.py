# SPDX-License-Identifier: AGPL-3.0-only
"""Export the textbook archive with YOLO labels and explicit annotation provenance."""

import argparse
import hashlib
import json
import zipfile
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    labels = ROOT / "data/textbook-circuits"
    verified = json.loads((labels / "reviewed.json").read_text())
    photos = json.loads((labels / "photo-labels.json").read_text())
    classes = verified["classes"]
    args.output.parent.mkdir(parents=True, exist_ok=True)
    manifest = []
    with (
        zipfile.ZipFile(args.archive) as source,
        zipfile.ZipFile(
            args.output, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=1
        ) as dest,
    ):
        for role, group in (("crop", verified["records"]), ("photo", photos["records"])):
            for row in group:
                data = source.read(row["file"])
                if hashlib.sha256(data).hexdigest() != row["sha256"]:
                    raise ValueError(row["file"])
                name = Path(row["file"]).name
                if role == "photo":
                    split = "photos"
                    text = (labels / "photo-labels" / row["label"]).read_text()
                    review = "page visually checked; includes screened detections and manually drawn boxes"
                else:
                    split = "duplicates" if row["duplicate"] else row["split"]
                    text = (labels / "labels" / row["label"]).read_text()
                    review = "visually checked by assistant"
                dest.writestr(f"images/{split}/{name}", data, compress_type=zipfile.ZIP_STORED)
                dest.writestr(f"labels/{split}/{Path(name).stem}.txt", text)
                manifest.append(
                    dict(
                        source=row["file"],
                        sha256=row["sha256"],
                        split=split,
                        review=review,
                        counts={
                            cls: sum(line.split()[0] == str(i) for line in text.splitlines())
                            for i, cls in enumerate(classes)
                        },
                    )
                )
        dest.writestr(
            "data.yaml",
            yaml.safe_dump(
                dict(train="images/train", val="images/val", test="images/test", names=classes)
            ),
        )
        dest.writestr("manifest.json", json.dumps(manifest, indent=2))
        dest.writestr(
            "README.txt",
            "The 19 diagram crops have visually checked component boxes. One duplicate is outside the splits. "
            "Each of the 100 photographed pages was visually inspected. Their boxes include screened detections "
            "and hand-drawn additions for missed symbols. Small, blurred and partially visible parts can be missing. "
            "The seven class names appear in data.yaml. The photo split is suitable for localized positive crops. "
            "The default dataset YAML uses the checked diagram splits. Images use the original archive bytes. "
            "Each TXT row gives class ID, box center x/y, width and height in normalized original-image coordinates. "
            "Current-direction arrowheads are background.\n",
        )
    summary = {
        split: {
            "images": sum(r["split"] == split for r in manifest),
            "boxes": sum(sum(r["counts"].values()) for r in manifest if r["split"] == split),
            "galvanometers": sum(
                r["counts"]["galvanometer"] for r in manifest if r["split"] == split
            ),
        }
        for split in sorted({r["split"] for r in manifest})
    }
    print(json.dumps(summary))


if __name__ == "__main__":
    main()
