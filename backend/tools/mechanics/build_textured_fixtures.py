# SPDX-License-Identifier: AGPL-3.0-only
"""Authored robustness fixtures: textured paper and mirrored (left-facing) systems.

Textured fixtures reuse the pendulum and incline scene graphs exactly and only
change the paper. Mirrored fixtures reflect a scene graph about x = width and
repaint it (so printed text stays readable), recording `params.direction = -1`;
every physical Value is unchanged because the solvers' right-facing convention
still describes them. Synthetic, authored, not recognition data.
"""

import copy
import json
from pathlib import Path

from PIL import ImageDraw

from ...domains.mechanics.scene import Scene
from .build_fixtures import fixtures, value
from .paint_scene import paint_scene

ROOT = Path(__file__).resolve().parents[3]
TEXTURED = {
    "pendulum_grid": ("pendulum", "grid"),
    "incline_ruled": ("incline", "ruled"),
}
MIRRORED = {
    "incline_mirrored": "incline",
    "projectile_mirrored": "projectile_ground",
    "spring_mirrored": "spring_horizontal",
    "table_pulley_mirrored": "table_pulley",
    "incline_pulley_mirrored": "incline_pulley",
}


def textured(scene: Scene, kind: str):
    image = paint_scene(scene)
    paper = image.copy()
    draw = ImageDraw.Draw(paper)
    faint = (206, 214, 224)
    if kind == "grid":
        for x in range(0, scene.image.width, 25):
            draw.line([(x, 0), (x, scene.image.height)], fill=faint, width=1)
        for y in range(0, scene.image.height, 25):
            draw.line([(0, y), (scene.image.width, y)], fill=faint, width=1)
    elif kind == "ruled":
        for y in range(18, scene.image.height, 22):
            draw.line([(0, y), (scene.image.width, y)], fill=(214, 206, 230), width=1)
        draw.line([(60, 0), (60, scene.image.height)], fill=(230, 160, 160), width=1)
    else:
        raise ValueError(kind)
    # Paint the diagram over the paper again so ink wins everywhere it was drawn.
    ink = image.convert("L").point(lambda v: 255 if v < 200 else 0)
    paper.paste(image, (0, 0), ink)
    return paper


def mirror_scene(document: dict) -> dict:
    """Reflect native geometry about x = width; SI x and x-velocity change sign."""
    s = copy.deepcopy(document)
    width = s["image"]["width"]

    def point(p):
        return [width - p[0], p[1]]

    def box(b):
        return [width - b[2], b[1], width - b[0], b[3]]

    def negate(v):
        if v and v["number"] is not None:
            v["number"] = -v["number"]

    for b in s["bodies"]:
        b["anchor"] = point(b["anchor"])
        b["bbox"] = box(b["bbox"])
        b["mask"] = [point(p) for p in b["mask"]]
        negate(b["initial"]["position"]["x"])
        negate(b["initial"]["velocity"]["x"])
    for sf in s["surfaces"]:
        sf["polyline"] = [point(p) for p in sf["polyline"]]
    for link in s["links"]:
        for end in ("a", "b"):
            link[end]["point"] = point(link[end]["point"])
        link["polyline"] = [point(p) for p in link["polyline"]]
    for pulley in s["pulleys"]:
        pulley["center"] = point(pulley["center"])
    for a in s["annotations"]:
        g = a["geometry"]
        g["points"] = [point(p) for p in g["points"]]
        if g.get("bbox"):
            g["bbox"] = box(g["bbox"])
        if g.get("start_deg") is not None and g.get("end_deg") is not None:
            g["start_deg"], g["end_deg"] = 180 - g["end_deg"], 180 - g["start_deg"]
    for f in s["forces"]:
        f["tail"], f["head"] = point(f["tail"]), point(f["head"])
    for repair in s["repairs"]:
        repair["segments"] = [[point(p) for p in seg] for seg in repair["segments"]]
    s["params"]["direction"] = value(-1, "1")
    return s


def write(scene: Scene, name: str, image, title: str, destination: Path):
    image.save(destination / f"{name}.png")
    document = scene.model_dump(mode="json", by_alias=True)
    document["image"]["path"] = f"{name}.png"
    (destination / f"{name}.json").write_text(
        json.dumps(document, indent=2) + "\n", encoding="utf-8"
    )


def mirrored(base: str) -> Scene:
    document = mirror_scene(fixtures()[base].model_dump(mode="json", by_alias=True))
    title = next(a for a in document["annotations"] if a["id"] == "title")
    title["geometry"]["text"] = f"SYNTHETIC / AUTHORED: {base.replace('_', ' ')}, mirrored"
    return Scene.model_validate(document)


def main():
    destination = ROOT / "fixtures" / "mechanics"
    for name, (base, kind) in TEXTURED.items():
        document = fixtures()[base].model_dump(mode="json", by_alias=True)
        document["annotations"][0]["geometry"]["text"] = (
            f"SYNTHETIC / AUTHORED: {base} on {kind} paper"
        )
        scene = Scene.model_validate(document)
        write(scene, name, textured(fixtures()[base], kind), "", destination)
    for name, base in MIRRORED.items():
        scene = mirrored(base)
        write(scene, name, paint_scene(scene), "", destination)
    print(f"Wrote {len(TEXTURED) + len(MIRRORED)} fixture pairs")


if __name__ == "__main__":
    main()
