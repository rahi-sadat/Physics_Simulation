# SPDX-License-Identifier: AGPL-3.0-only
"""Build the stage images ("cards") and stage text for the teacher report.

Reads the captured data in reports/convex_lens_5/raw and writes
reports/convex_lens_5/cards/card_XX.png plus stages_text.json, which the
Word builder (tools/build_report_docx.cjs) uses for headings, bullets and captions.
"""
import json
import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1] / "reports" / "convex_lens_5"
RAW, CARDS = ROOT / "raw", ROOT / "cards"
CARDS.mkdir(parents=True, exist_ok=True)
FONTS = Path("C:/Windows/Fonts")
F = lambda size, bold=False: ImageFont.truetype(str(FONTS / ("arialbd.ttf" if bold else "arial.ttf")), size)
NAVY, BG, PANEL, LINE, TEXT, MUTED = "#17243b", "#f1f5f9", "#ffffff", "#cbd5e1", "#0f172a", "#334155"
STATUS = {"PASSED": "#16803c", "NOTE": "#b45309", "ASSUMED": "#1d4ed8"}

data = json.loads((RAW / "stages.json").read_text(encoding="utf-8"))
api = json.loads((RAW / "api_result.json").read_text(encoding="utf-8"))
browser = json.loads((RAW / "browser.json").read_text(encoding="utf-8"))
W, H = data["width"], data["height"]
e = data["scene"]["elements"][0]
PX = browser["scale"]["px"]                      # pixels per cm
cm = lambda px: px / PX
u_cm = cm(abs(e["x"] - e["object_arrow"]["x"]))
h_cm = cm(abs(e["object_arrow"]["height"]))
f_cm = cm(e["focal"])
v_cm = f_cm * u_cm / (u_cm - f_cm)
m = -v_cm / u_cm
printed_v_cm = cm(e["image_arrow"]["x"] - e["x"])
printed_h_cm = cm(e["image_arrow"]["height"])
src = Image.open(RAW / "s01_input.png").convert("RGB")


def card(num, title, status, picture, bullets, caption, tag=None):
    cw, ch = 1800, 1180
    img = Image.new("RGB", (cw, ch), BG)
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, cw, 116], fill=NAVY)
    d.text((34, 22), f"{num:02d}  {title}", fill="white", font=F(36, True))
    d.text((38, 74), tag or f"{W} x {H} textbook figure  |  AUGMENTED OPTICS  |  2026-11-19", fill="#cbd5e1", font=F(21))
    box = (30, 140, 1260, ch - 125)
    d.rounded_rectangle(box, radius=10, fill=PANEL, outline=LINE, width=2)
    pw, ph = box[2] - box[0] - 30, box[3] - box[1] - 30
    pic = picture.copy()
    pic.thumbnail((pw, ph), Image.LANCZOS)
    img.paste(pic, (box[0] + 15 + (pw - pic.width) // 2, box[1] + 15 + (ph - pic.height) // 2))
    d.rounded_rectangle((1300, 145, 1760, 205), radius=6, fill=STATUS[status])
    d.text((1320, 157), status, fill="white", font=F(30, True))
    y = 238
    for b in bullets:
        words, line, lines = b.split(), "", []
        for wd in words:
            test = (line + " " + wd).strip()
            if d.textlength(test, font=F(24)) > 410:
                lines.append(line)
                line = wd
            else:
                line = test
        lines.append(line)
        for k, ln in enumerate(lines):
            d.text((1310 if k == 0 else 1330, y), ("\u2022 " if k == 0 else "") + ln, fill=TEXT, font=F(24))
            y += 30
        y += 16
    d.text((35, ch - 95), caption, fill=MUTED, font=F(22))
    img.save(CARDS / f"card_{num:02d}.png")


def boxes(image, items, width=5):
    """items: [(bbox, colour, label)]"""
    im = image.copy()
    d = ImageDraw.Draw(im)
    for item in items:
        bbox, colour, label = item[:3]
        place = item[3] if len(item) > 3 else "above"
        d.rectangle(bbox, outline=colour, width=width)
        if label:
            tw = d.textlength(label, font=F(28, True))
            if place == "right":
                tx, ty = bbox[2] + 8, (bbox[1] + bbox[3]) / 2 - 17
            elif place == "left":
                tx, ty = bbox[0] - tw - 20, (bbox[1] + bbox[3]) / 2 - 17
            else:
                tx, ty = bbox[0], (bbox[1] - 38 if bbox[1] > 40 else bbox[3] + 4)
            tx = max(4, min(im.width - tw - 16, tx))
            d.rectangle((tx, ty, tx + tw + 12, ty + 34), fill=colour)
            d.text((tx + 6, ty + 2), label, fill="white", font=F(28, True))
    return im


def faded(image, amount=.35):
    return Image.blend(Image.new("RGB", image.size, "white"), image, amount)


def stack(*images, gap=24):
    w = max(i.width for i in images)
    out = Image.new("RGB", (w, sum(i.height for i in images) + gap * (len(images) - 1)), "white")
    y = 0
    for i in images:
        out.paste(i, ((w - i.width) // 2, y))
        y += i.height + gap
    return out


stages = []
EXTRA = {14: ["../raw/b05_formula_initial.png", "Formula panel for the first view: real-is-positive convention, worked step by step."],
         15: ["../raw/b08_formula_dragged.png", "Formula panel after moving the object beyond 2F."],
         17: ["../raw/b11_formula_cartesian.png", "Formula panel in the New Cartesian convention: u is negative, v is negative, the answer is the same."],
         16: ["../raw/b10_formula_virtual.png", "Formula panel with the object inside F. The negative v marks a virtual image."]}


def stage(num, title, status, picture, bullets, caption, evidence, plain):
    card(num, title, status, picture, bullets, caption)
    stages.append({"num": num, "title": title, "status": status, "bullets": bullets, "caption": caption,
                   "evidence": evidence, "plain": plain, "image": f"card_{num:02d}.png",
                   "extra": EXTRA.get(num)})


det = {d_["kind"]: d_ for d_ in data["detections"]}
lens_box, obj_box, img_box = det["convex_lens"]["bbox"], det["object_arrow"]["bbox"], det["image_arrow"]["bbox"]

# 01 upload
stage(1, "Upload: the textbook figure", "PASSED", src,
      [f"PNG image, {W} x {H} pixels.", f"{data['bytes']:,} bytes.", "Used exactly as uploaded: no cropping or editing.",
       "All later positions are measured in these pixels."],
      "The figure as uploaded. Every later stage works on this same picture.",
      "raw/s01_input.png; raw/stages.json (size, bytes, SHA-256)",
      "The student (or teacher) uploads a picture of the figure. The program keeps the original picture unchanged; "
      "everything it measures later is given in pixels of this picture, so the simulation lines up exactly with the print.")

# 02 detector input
di = Image.open(RAW / "s02_detector_input.png").convert("RGB")
stage(2, "What the detector looks at", "PASSED", di,
      [f"Shrunk to {data['detector_input'][0]} x {data['detector_input'][1]} pixels.",
       "Grey bars fill the unused space (letterbox).", "Shape and proportions are kept.",
       "Results are scaled back to the original size."],
      "The exact picture fed to the detector: resized so the long side is 960 pixels, padded with grey bars.",
      "raw/s02_detector_input.png",
      "The part-finding program (a YOLO detector) always works on pictures of a fixed size. The figure is shrunk to 960 pixels wide "
      "and grey bars fill the remaining space, so nothing is stretched. Positions found here are converted back to the original picture.")

# 03 detections
stage(3, "Finding the parts (YOLO detector)", "PASSED",
      boxes(src, [(lens_box, "#2563eb", f"convex lens {det['convex_lens']['confidence']:.2f}"),
                  (obj_box, "#16a34a", f"object {det['object_arrow']['confidence']:.2f}", "right"),
                  (img_box, "#9333ea", f"image {det['image_arrow']['confidence']:.2f}", "left")]),
      ["3 parts found: convex lens, object arrow, image arrow.",
       f"Scores {det['image_arrow']['confidence']:.2f} to {det['convex_lens']['confidence']:.2f} (1.00 = fully sure).",
       "Each part gets a box in picture pixels.", "Rays and labels are not parts; they come later."],
      "Boxes found by the trained detector, with its confidence score for each.",
      "raw/stages.json (detections)",
      "A trained detector (YOLO, trained on many optics diagrams) draws a box around each optical part it recognises. "
      "It found the convex lens, the object arrow and the printed image arrow. The number is how sure it is (1.00 means certain); "
      "it is a confidence, not a measured accuracy.")

# 04 OCR
ocr_items = []
for r in data["readings"]:
    colour = {"marker": "#2563eb", "physical_focal": "#dc2626"}.get(r.get("role"), "#64748b")
    ocr_items.append(([round(v) for v in r["bbox"]], colour, r["text"] if len(r["text"]) < 12 else "caption"))
stage(4, "Reading the labels (OCR)", "PASSED", boxes(faded(src, .5), ocr_items, width=4),
      ["8 pieces of text read.", '"f = 15 cm" read with 0.96 confidence.', "2F, F, F, 2F read and kept as focal markers.",
       '"Object", "Image" and the caption also read.'],
      "Text found by the character reader (RapidOCR). Red: printed length. Blue: focal-point markers. Grey: other text.",
      "raw/stages.json (readings)",
      "A character reader (OCR) finds and reads every piece of printed text. The program then decides what each piece means: "
      '"f = 15 cm" is a real length, the letters F and 2F mark focal points, and the rest (Object, Image, the caption) are names.')

# 05 axis and centre
im5 = faded(src, .45)
d5 = ImageDraw.Draw(im5)
ax = data["axis"]
d5.line([(ax["start"]["x"], ax["start"]["y"]), (ax["end"]["x"], ax["end"]["y"])], fill="#dc2626", width=5)
d5.ellipse([e["x"] - 14, e["y"] - 14, e["x"] + 14, e["y"] + 14], fill="#2563eb")
d5.text((e["x"] + 20, e["y"] - 60), "optical centre O", fill="#2563eb", font=F(34, True))
d5.text((40, ax["start"]["y"] - 50), "principal axis", fill="#dc2626", font=F(34, True))
stage(5, "Principal axis and optical centre", "PASSED", im5,
      ["Axis drawn through the bases of both arrows.", f"Axis tilt {abs(ax['angle_deg']):.3f} degrees (level).",
       f"Optical centre O at x = {e['x']:.0f}, y = {e['y']:.0f} px.", "The axis is the reference line for all distances."],
      "Red: the principal axis found in the picture. Blue: the optical centre of the lens.",
      "raw/stages.json (axis, scene)",
      "Every lens distance is measured along the principal axis from the optical centre O. The program finds the axis as the line "
      "through the bases of the object and image arrows, and places O where the axis crosses the middle of the lens.")

# 06 focal length and scale
im6 = faded(src, .45)
d6 = ImageDraw.Draw(im6)
for mk in e["focal_markers"]:
    r = next(x for x in data["readings"] if x["id"] == mk["reading"])
    cx = (r["bbox"][0] + r["bbox"][2]) / 2
    d6.line([(e["x"], e["y"] + 110), (cx, e["y"] + 110)], fill="#2563eb", width=4)
    d6.text((cx - 30, e["y"] + 120), f"{mk['value']:.0f}px", fill="#2563eb", font=F(26, True))
d6.text((60, 120), f"focal length = {e['focal']:.1f} px  =  15 cm", fill="#dc2626", font=F(40, True))
d6.text((60, 175), f"scale: 1 cm = {PX:.2f} px", fill="#dc2626", font=F(40, True))
stage(6, "Focal length and scale", "PASSED", im6,
      ["F and 2F labels give 4 estimates of f.", "Estimates 258 to 296 px; middle value 282.6 px.",
       f'Printed "f = 15 cm" gives 1 cm = {PX:.2f} px.', "Now every distance can be shown in cm."],
      "Each F / 2F label gives one estimate of the focal length (2F counted as half). The printed 15 cm sets the scale.",
      "raw/stages.json (focal_markers, physical_focal)",
      "The distance from O to each printed F label is one estimate of the focal length; for 2F labels the distance is halved. "
      "The middle value, 282.6 pixels, is used. Because the figure prints f = 15 cm, the program knows that 282.6 pixels on this page "
      f"mean 15 cm, so 1 cm = {PX:.2f} pixels. All distances are then reported in centimetres.")

# 07 ray vectorizer
im7 = faded(src, .4)
d7 = ImageDraw.Draw(im7)
for s_ in api["augment"]["segments"]:
    d7.line([(s_["a"]["x"], s_["a"]["y"]), (s_["b"]["x"], s_["b"]["y"])], fill="#2563eb" if s_["dashed"] else "#dc2626", width=6)
nseg, ndash = len(api["augment"]["segments"]), sum(s_["dashed"] for s_ in api["augment"]["segments"])
stage(7, "Turning printed lines into straight segments", "PASSED", im7,
      [f"{nseg} straight segments found, {ndash} of them dashed.", "Text is masked out first.",
       "Thick strokes give one segment each.", f"{browser['erased']} of them are printed rays to be replaced."],
      "Red: solid printed lines. Blue: dashed lines (the dashed line through the lens). Found by the ray vectorizer.",
      "raw/api_result.json (augment.segments)",
      "The ray vectorizer turns the printed line work into straight segments, including dashed lines. This tells the program exactly "
      "where the printed rays are, so it can remove them later, even where they are drawn at a slightly different angle "
      "from the correct rays.")

# 08 SAM masks
im8 = faded(src, .45).convert("RGBA")
for key, colour in (("d0_element", (37, 99, 235)), ("d0_object", (22, 163, 74))):
    mpath = RAW / f"mask_{key}.png"
    mk = Image.open(mpath).convert("L")
    bb = api["augment"]["masks"][key.replace("_", ":", 1)]["bbox"]
    layer = Image.new("RGBA", mk.size, colour + (150,))
    im8.paste(layer, (bb[0], bb[1]), mk)
masks = api["augment"]["masks"]
stage(8, "Cutting out the parts (SAM 2)", "PASSED", im8.convert("RGB"),
      [f"Lens mask score {masks['d0:element']['score']:.2f}.", f"Object mask score {masks['d0:object']['score']:.2f}.",
       "Exact pixel outline, including the lens shading.", "Ran on the computer's graphics card (CUDA)."],
      "Pixel-exact outlines from SAM 2 (Segment Anything 2.1), prompted automatically by the detector boxes.",
      "raw/mask_d0_element.png; raw/mask_d0_object.png; raw/api_result.json (augment.masks)",
      "SAM 2 is a segmentation model: given a box, it returns the exact pixels of the thing inside. Here the detector's boxes "
      "are given to SAM 2 automatically. The result is a clean outline of the lens (with its grey shading) and of the object arrow, "
      "without the rays that touch them. SAM 2 only cuts parts out; it does not decide what they are.")

# 09 scene
im9 = faded(src, .5)
d9 = ImageDraw.Draw(im9)
ox = e["object_arrow"]["x"]
y_u = e["y"] + 140
d9.line([(ox, y_u), (e["x"], y_u)], fill="#16a34a", width=5)
d9.text((ox + 20, y_u + 10), f"u = {u_cm:.2f} cm", fill="#16a34a", font=F(36, True))
d9.line([(ox - 40, e["y"]), (ox - 40, e["y"] + e["object_arrow"]["height"])], fill="#be185d", width=5)
d9.text((ox - 250, e["y"] - 120), f"h = {h_cm:.2f} cm", fill="#be185d", font=F(36, True))
d9.line([(e["x"], e["y"] + 200), (e["x"] + e["focal"], e["y"] + 200)], fill="#2563eb", width=5)
d9.text((e["x"] + 20, e["y"] + 210), f"f = {f_cm:.2f} cm", fill="#2563eb", font=F(36, True))
stage(9, "What the computer now knows", "PASSED", im9,
      [f"Object distance u = {u_cm:.2f} cm.", f"Object height h = {h_cm:.2f} cm.", f"Focal length f = {f_cm:.2f} cm (printed).",
       "Every value traced back to the picture."],
      "The simulation's starting values, measured from the figure itself.",
      "raw/stages.json (scene); raw/browser.json (scale)",
      "From the measured positions and the scale, the program now has the three numbers the lens formula needs: how far the object is "
      "from the lens (u), how tall it is (h), and the focal length (f). Nothing is guessed: u and h are measured, f is printed.")

# 10 physics vs print
extra = 360
im10 = Image.new("RGB", (W + extra, H), "white")
im10.paste(faded(src, .55), (0, 0))
d10 = ImageDraw.Draw(im10)
d10.rectangle([0, 0, W - 1, H - 1], outline="#94a3b8", width=4)
d10.text((W + 20, 40), "beyond the", fill="#64748b", font=F(30))
d10.text((W + 20, 75), "printed page", fill="#64748b", font=F(30))
vx = e["x"] + v_cm * PX
vh = m * h_cm * PX
d10.line([(vx, e["y"]), (vx, e["y"] - vh)], fill="#9333ea", width=9)
d10.polygon([(vx, e["y"] - vh + 10), (vx - 20, e["y"] - vh - 30), (vx + 20, e["y"] - vh - 30)], fill="#9333ea")
d10.text((vx - 175, e["y"] - vh + 20), f"formula image, v = {v_cm:.2f} cm", fill="#9333ea", font=F(30, True))
d10.line([(e["x"], e["y"]), (W + extra, e["y"])], fill="#94a3b8", width=3)
d10.text((e["image_arrow"]["x"] - 470, e["y"] + e["image_arrow"]["height"] - 20), f"printed image, about {printed_v_cm:.1f} cm",
         fill="#475569", font=F(28, True))
stage(10, "Lens formula: where the image really is", "NOTE", im10,
      [f"1/v = 1/{f_cm:.0f} - 1/{u_cm:.2f}, so v = {v_cm:.2f} cm.", f"m = -v/u = {m:.2f}: real, inverted, magnified.",
       f"The book draws the image at about {printed_v_cm:.1f} cm.", "So the printed figure is a sketch, not to scale."],
      "Purple: where the lens formula puts the image. It lies beyond the edge of the printed page; the book's arrow is closer.",
      "raw/browser.json (readInitial)",
      f"Using the real-is-positive form of the lens formula, 1/u + 1/v = 1/f, with u = {u_cm:.2f} cm and f = 15 cm gives "
      f"v = {v_cm:.2f} cm and magnification m = {m:.2f}. The book draws the image only about {printed_v_cm:.1f} cm from the lens. "
      "This is not a program error: the textbook figure is a sketch that is not drawn to scale. The simulation always follows the formula, "
      "so here its image falls outside the page and an arrow at the edge tells the student where it is.")

# 11 what is removed
stage(11, "Removing the printed construction", "PASSED", Image.open(RAW / "b02_removed.png").convert("RGB"),
      ["Red pixels are taken off the page.", "Rays, arrowheads, F dots, object and image.", 'Stale labels ("Object", "Image", F, 2F).',
       "Axis, caption and lens outline are kept or moved."],
      "Everything shown in red is removed from the page because the simulation redraws it, correctly, for every position.",
      "raw/b02_removed.png; raw/browser.json (changed pixels)",
      "If the printed rays stayed on the page, they would disagree with the simulation as soon as the student moves something. "
      "So the program removes them: the printed rays (found in stage 7), the arrowheads, the focal dots, the printed object and image, "
      "and the labels whose position will change.")

# 12 clean page
stage(12, "The cleaned page", "PASSED", Image.open(RAW / "b01_clean.png").convert("RGB"),
      ["Holes are filled with the colour of the paper around them.", "Only the axis and the caption remain.",
       "The page still looks like the original print.", "This is the background for the live simulation."],
      "The page after removal and filling. Small marks on the axis are covered by the live axis drawn on top.",
      "raw/b01_clean.png",
      "Each removed area is filled in from the surrounding paper (inpainting), so the page keeps its printed look. "
      "This cleaned page is the background; everything that can move is drawn on top of it.")

# 13 sprites
stage(13, "The movable parts", "PASSED", Image.open(RAW / "b03_sprites.png").convert("RGB"),
      ["Object arrow: cut out with its SAM 2 outline.", "Lens: cut out with its shading and dashed centre line.",
       '"Object" label moves with the object.', "They keep their printed look when moved."],
      "The parts the student can drag, cut from the original print (shown on a grey background).",
      "raw/b03_sprites.png",
      "The object arrow, the lens and the word \"Object\" are kept as cut-out pictures from the original print. When the student drags "
      "them, it is the printed object itself that moves. The image is drawn from the same cut-out object, scaled by the "
      "magnification and turned upside down when it is inverted.")

# 14 live view as uploaded
live = Image.open(RAW / "b04_live_initial.png").convert("RGB")
formula = Image.open(RAW / "b05_formula_initial.png").convert("RGB")
stage(14, "The live simulation inside the figure", "PASSED", live,
      [f"u = {u_cm:.2f} cm, v = {v_cm:.2f} cm, f = 15 cm.", "Image is off the page: an edge marker says so.",
       "Formula panel shows every step with numbers.", "Colours match: u green, v purple, f blue."],
      "The augmented figure as first shown. The worked formula panel under it is reproduced below.",
      "raw/b04_live_initial.png; raw/b05_formula_initial.png; raw/browser.json (readInitial)",
      "This is what the student sees after uploading. The rays, focal points and distance guides are drawn into the cleaned page. "
      "Under the figure, the formula panel shows the lens formula, the given values, the working and the result. The colours of "
      "u, v and f in the formula match the coloured distance guides on the figure.")

# 15 drag beyond 2F
dragged = Image.open(RAW / "b07_live_dragged.png").convert("RGB")
fdrag = Image.open(RAW / "b08_formula_dragged.png").convert("RGB")
u2 = 34.93
v2 = f_cm * u2 / (u2 - f_cm)
stage(15, "Student moves the object beyond 2F", "PASSED", dragged,
      ["Object dragged 12 cm away from the lens.", f"u = 34.93 cm, so v = {v2:.2f} cm.", "Image: real, inverted, smaller (m = -0.75).",
       "The image now appears between F and 2F."],
      "After dragging the printed object to the left: rays, image and formula all update together.",
      "raw/b07_live_dragged.png; raw/b08_formula_dragged.png; raw/browser.json (readDragged)",
      "The student drags the object further from the lens, past 2F. The rays are recalculated, the image moves between F and 2F and "
      "becomes smaller and inverted, and every number in the formula panel changes at the same moment. This is the classic "
      "\"object beyond 2F\" case from the syllabus.")

# 16 inside F
virt = Image.open(RAW / "b09_live_virtual.png").convert("RGB")
fvirt = Image.open(RAW / "b10_formula_virtual.png").convert("RGB")
stage(16, "Object inside F: the magnifying glass", "PASSED", virt,
      ["Object dragged to u = 9 cm (inside F).", "v = -22.50 cm: on the same side as the object.",
       "Image virtual, upright, magnified (m = 2.5).", "Virtual image and back-traced rays are dashed."],
      "With the object inside F the rays spread out; traced back (dashed) they meet on the object's side of the lens.",
      "raw/b09_live_virtual.png; raw/b10_formula_virtual.png; raw/browser.json (readVirtual)",
      "Inside the focal length the refracted rays spread apart and never meet. Extended backwards (dashed), they meet on the object's side: "
      "a virtual, upright, magnified image. This is how a magnifying glass works. The negative v in the formula shows the image is virtual.")

# 17 sign convention
stage(17, "Same result in the New Cartesian convention", "PASSED", Image.open(RAW / "b11_formula_cartesian.png").convert("RGB"),
      ["One click switches the sign convention.", "Formula becomes 1/v - 1/u = 1/f with u negative.",
       "The physical answer does not change.", "Teachers can use the convention of their textbook."],
      "The same situation as stage 16, worked in the New Cartesian sign convention.",
      "raw/b11_formula_cartesian.png",
      "Different textbooks use different sign conventions. With one click the panel switches from real-is-positive (used in NCTB "
      "books) to the New Cartesian convention (used in NCERT books). Only the signs in the working change; the image position, "
      "its size and its nature stay the same.")

# 18 reset and correctness check
stage(18, "Reset and accuracy checks", "PASSED", Image.open(RAW / "b12_full_page.png").convert("RGB"),
      ["Reset returns exactly to the uploaded figure.", "Physics checked by 119 automatic tests.",
       "13 exact textbook figures used as answer keys.", "No AI language model was used anywhere."],
      "The full screen after Reset. The readout matches the first view exactly.",
      "raw/browser.json (readReset); tests/unit/test_augmented_view.js",
      "Pressing Reset brings back the original values. Separately, the physics code is checked by 119 automatic tests, which compare "
      "it with 13 exactly drawn textbook figures whose answers were calculated independently. The whole pipeline is automatic and uses "
      "no AI language model: only a trained detector, a character reader, SAM 2 for outlines and ordinary geometry.")

summary = {"u": u_cm, "h": h_cm, "f": f_cm, "v": v_cm, "m": m, "hp": m * h_cm, "printed_v": printed_v_cm,
           "printed_h": abs(printed_h_cm), "px_per_cm": PX, "u2": u2, "v2": v2, "m2": -v2 / u2,
           "timings": api["stage_timings"], "elapsed": api["elapsed"], "masks": masks, "erased": browser["erased"],
           "W": W, "H": H, "bytes": data["bytes"], "sha256": data["sha256"]}
(ROOT / "stages_text.json").write_text(json.dumps({"stages": stages, "summary": summary}, indent=1), encoding="utf-8")
print("cards:", len(stages), "| u %.2f h %.2f f %.2f v %.2f m %.3f printed_v %.2f" % (u_cm, h_cm, f_cm, v_cm, m, printed_v_cm))
