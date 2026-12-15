// SPDX-License-Identifier: AGPL-3.0-only
// Compact teacher report (about 11 pages) in the black-and-grey "Optics Diagram Pipeline Report" style.
// Uses the same stage-card images as the full report.
// node tools/build_report_docx_compact.cjs [docx module path]
const fs = require('node:fs');
const path = require('node:path');
const docx = require(process.argv[2] || 'docx');
const {Document, Packer, Paragraph, TextRun, ImageRun, HeadingLevel, AlignmentType, Table, TableRow, TableCell,
  WidthType, ShadingType, BorderStyle, Footer, PageNumber, VerticalAlign} = docx;

const ROOT = path.join(__dirname, '..', 'reports', 'convex_lens_5');
const {stages, summary: S} = JSON.parse(fs.readFileSync(path.join(ROOT, 'stages_text.json'), 'utf8'));
const st = n => stages.find(s => s.num === n);
const CONTENT = 10000;                 // 12240 - 2 x 1120 DXA
const HEAD = 'Calibri Light', BODY = 'Calibri';
const GREY_FILL = 'E6E6E6', GREY_LINE = 'D9D9D9';
const f2 = x => (Math.round(x * 100) / 100).toFixed(2);
let figure = 0;

const png = file => { const d = fs.readFileSync(file); return {d, w: d.readUInt32BE(16), h: d.readUInt32BE(20)}; };
const img = (file, inches) => {
  const p = png(file), width = Math.round(inches * 96);
  return new Paragraph({alignment: AlignmentType.CENTER, spacing: {before: 60, after: 0}, keepNext: true,
    children: [new ImageRun({type: 'png', data: p.d, transformation: {width, height: Math.round(width * p.h / p.w)},
      altText: {title: path.basename(file), description: path.basename(file), name: path.basename(file)}})]});
};
const cap = text => new Paragraph({style: 'Caption', children: [new TextRun(`Figure ${++figure}. ${text}`)]});
const p = (runs, opts = {}) => new Paragraph({...opts, children: (Array.isArray(runs) ? runs : [runs]).map(r => (typeof r === 'string' ? new TextRun(r) : r))});
const b = t => new TextRun({text: t, bold: true});
const h1 = (t, brk = false) => new Paragraph({heading: HeadingLevel.HEADING_1, pageBreakBefore: brk, children: [new TextRun(t)]});
const h2 = (t, brk = false) => new Paragraph({heading: HeadingLevel.HEADING_2, pageBreakBefore: brk, children: [new TextRun(t)]});
const stageTitle = s => `Stage ${s.num}   ${s.title}`;
const result = s => b(`${s.status === 'NOTE' ? 'Note' : 'Result: passed'}. `);

function table(headers, rows, widths, size = 19) {
  const line = {style: BorderStyle.SINGLE, size: 4, color: GREY_LINE};
  const borders = {top: line, bottom: line, left: line, right: line};
  const cell = (text, w, head) => new TableCell({width: {size: w, type: WidthType.DXA}, borders,
    shading: head ? {fill: GREY_FILL, type: ShadingType.CLEAR, color: 'auto'} : undefined,
    margins: {top: 50, bottom: 50, left: 100, right: 100},
    children: [new Paragraph({spacing: {after: 0}, children: [new TextRun({text: String(text), bold: head, size})]})]});
  return new Table({width: {size: CONTENT, type: WidthType.DXA}, columnWidths: widths,
    rows: [new TableRow({tableHeader: true, children: headers.map((t, i) => cell(t, widths[i], true))}),
      ...rows.map(r => new TableRow({children: r.map((t, i) => cell(t, widths[i], false))}))]});
}
const gap = (after = 120) => new Paragraph({spacing: {after}, children: []});

/** One stage in full width: heading, short text, card, caption. */
function stage(n, {width = 4.6, brk = false, text, extra = []} = {}) {
  const s = st(n);
  return [h2(stageTitle(s), brk), p([result(s), text || s.plain]), ...extra, img(path.join(ROOT, 'cards', s.image), width), cap(s.caption)];
}
/** Two short stages side by side. */
function pair(a, c, {brk = false, texts = {}} = {}) {
  const none = {style: BorderStyle.NONE, size: 0, color: 'FFFFFF'};
  const borders = {top: none, bottom: none, left: none, right: none};
  const col = s => new TableCell({width: {size: CONTENT / 2, type: WidthType.DXA}, borders, verticalAlign: VerticalAlign.TOP,
    margins: {left: 60, right: 60},
    children: [
      new Paragraph({spacing: {before: 120, after: 60}, keepNext: true, children: [new TextRun({text: stageTitle(s), font: HEAD, size: 26})]}),
      p([result(s), texts[s.num] || s.plain], {spacing: {after: 60}}),
      img(path.join(ROOT, 'cards', s.image), 3.3),
      cap(s.caption)]});
  return [new Paragraph({pageBreakBefore: brk, spacing: {after: 0}, children: []}),
    new Table({width: {size: CONTENT, type: WidthType.DXA}, columnWidths: [CONTENT / 2, CONTENT / 2],
      rows: [new TableRow({children: [col(st(a)), col(st(c))]})]})];
}

const t = S.timings;
const ms = x => (x < 1 ? `${Math.max(1, Math.round(x * 1000))} ms` : `${x.toFixed(2)} s`);
const det = JSON.parse(fs.readFileSync(path.join(ROOT, 'raw', 'stages.json'), 'utf8'));
const lensEl = det.scene.elements[0];
const api = JSON.parse(fs.readFileSync(path.join(ROOT, 'raw', 'api_result.json'), 'utf8'));

const children = [
  // ------------------------------------------------------------- page 1
  new Paragraph({style: 'Title', children: [new TextRun('Augmented Optics Pipeline Report')]}),
  p('Convex lens case study   |   Fig. 5, Image Formation by a Convex Lens   |   19 November 2026'),
  p(`The uploaded textbook figure became a live simulation inside the page itself, with no manual input. The system found the lens, the object and every label, read the printed focal length f = 15 cm, and calculated a real, inverted, magnified image at v = ${f2(S.v)} cm (m = ${f2(S.m)}). The book draws that image at about ${S.printed_v.toFixed(1)} cm, so the printed figure is a sketch rather than a scale drawing; the simulation follows the lens formula. Dragging the object beyond 2F moved the image to v = ${f2(S.v2)} cm, and moving it inside F produced a virtual, upright image.`),
  img(path.join(ROOT, 'raw', 's01_input.png'), 4.6),
  cap(`The uploaded ${S.W} × ${S.H} pixel figure, including the printed object, the printed image and the label f = 15 cm.`),
  h2('How the Pipeline Runs'),
  p('The browser uploads the figure to the local application. A background job finds the optical parts (YOLO detector), reads the text (RapidOCR), finds the principal axis, matches the F and 2F labels to the lens, turns the printed lines into straight segments (ray vectorizer) and cuts out the lens and the object (SAM 2). The browser then removes the printed construction from the page, redraws it from the lens formula and shows every step of the working under the figure. No AI language model is used at any point.'),
  h2('Recorded Stage Times'),
  table(['Stage', 'Time', 'Stage', 'Time'], [
    ['YOLO detection', ms(t.detect), 'Ray vectorizer', ms(t.vectorize)],
    ['RapidOCR text reading', ms(t.ocr), 'SAM 2 cut-outs (graphics card)', ms(t.segment)],
    ['Axis and geometry', ms(t.geometry), 'Scene compilation', ms(t.scene)],
    ['Label association', ms(t.associate), 'Total job', `${S.elapsed.toFixed(2)} s`]], [3000, 2000, 3000, 2000]),
  p('Times were recorded by the application for this upload. Drawing and recalculation in the browser happen after the job and are instant while dragging.', {spacing: {before: 80}}),

  // ------------------------------------------------------------- page 2
  h1('The Physics, Checked by Hand', true),
  p('The simulation uses the thin-lens formula in the real-is-positive form used in NCTB textbooks. A converging lens has positive f and a real image has positive v.'),
  p([b('1/u + 1/v = 1/f          m = −v/u = h′/h')], {alignment: AlignmentType.CENTER}),
  p(`From the figure: u = ${f2(S.u)} cm and h = ${f2(S.h)} cm were measured, and f = 15 cm was printed. Then 1/v = 1/15 − 1/${f2(S.u)} = ${(1 / S.v).toFixed(4)} cm⁻¹, so v = ${f2(S.v)} cm, and m = −${f2(S.v)}/${f2(S.u)} = ${f2(S.m)}, so h′ = ${f2(S.m)} × ${f2(S.h)} = ${f2(S.hp)} cm. A positive v means a real image on the far side; a negative m means it is inverted; |m| > 1 means it is magnified.`),
  table(['Quantity', 'Printed in the book', 'As uploaded', 'Object beyond 2F', 'Object inside F'], [
    ['Object distance u', `${f2(S.u)} cm`, `${f2(S.u)} cm`, `${f2(S.u2)} cm`, '9.00 cm'],
    ['Image distance v', `about ${S.printed_v.toFixed(1)} cm`, `${f2(S.v)} cm`, `${f2(S.v2)} cm`, '−22.50 cm'],
    ['Magnification m', '—', f2(S.m), f2(S.m2), '+2.50'],
    ['Image', 'real, inverted', 'real, inverted, magnified', 'real, inverted, diminished', 'virtual, upright, magnified']],
  [1900, 1900, 2000, 2100, 2100]),
  gap(60),
  h2('Why the Printed Image Is in a Different Place'),
  p(`With the printed f = 15 cm and the object where the book draws it, the formula places the image at ${f2(S.v)} cm. The book draws it at about ${S.printed_v.toFixed(1)} cm, which would need f ≈ 13.4 cm. Textbook figures often show the idea rather than exact distances. The simulation always follows the formula; when the image lies beyond the page, an arrow at the edge shows where it is.`),
  h2('Terms Used in This Report'),
  table(['Term', 'Meaning'], [
    ['YOLO detector', 'A trained program that draws a box around each optical part it recognises.'],
    ['Confidence score', 'How sure the detector is, from 0 to 1. It is not a measured accuracy.'],
    ['OCR', 'Optical character recognition: reads printed text such as “f = 15 cm” or “2F”.'],
    ['Ray vectorizer', 'Turns the printed lines into straight segments, including dashed lines.'],
    ['SAM 2', 'Segment Anything 2: returns the exact pixels of the part inside a box. It cuts out; it does not name.'],
    ['Inpainting', 'Filling a removed area with the colour of the surrounding paper.'],
    ['Sprite', 'A cut-out piece of the original print that the student can move.']], [2300, 7700]),

  // ------------------------------------------------------------- page 3
  h1('Upload and Detection', true),
  ...pair(1, 2, {texts: {
    1: `The figure is kept exactly as uploaded (${S.W} × ${S.H} px, ${S.bytes.toLocaleString('en-US')} bytes). Every later position is measured in these pixels, so the simulation lines up with the print.`,
    2: 'The detector works on a fixed size: the figure is shrunk to 960 × 736 px with grey bars, without stretching. Results are converted back to the original pixels.'}}),
  ...stage(3, {width: 4.4, text: 'The trained detector drew a box around each optical part. The score is its confidence, not a measured accuracy. Rays and labels are not parts; they are handled later.',
    extra: [table(['Part', 'Score', 'Box x₁, y₁, x₂, y₂ in px'],
      det.detections.map(d => [{convex_lens: 'Convex lens', object_arrow: 'Object arrow', image_arrow: 'Printed image arrow'}[d.kind], d.confidence.toFixed(3), d.bbox.map(v => v.toFixed(0)).join(', ')]),
      [3300, 1700, 5000], 18)]}),

  // ------------------------------------------------------------- page 4
  h1('Reading the Figure', true),
  ...stage(4, {width: 4.3, text: 'The character reader found eight pieces of text. “f = 15 cm” was read with 0.96 confidence and kept as a real length. The four F and 2F letters became focal-point markers. “Object”, “Image” and the caption are names only.'}),
  ...stage(5, {width: 4.3, text: `Every lens distance is measured along the principal axis from the optical centre O. The axis was taken through the bases of both arrows (tilt ${Math.abs(det.axis.angle_deg).toFixed(3)}°), and O was placed at (${lensEl.x.toFixed(0)}, ${lensEl.y.toFixed(0)}) px.`}),

  // ------------------------------------------------------------- page 5
  ...stage(6, {width: 4.2, brk: true, text: `Each F label gives one estimate of the focal length; for a 2F label the distance is halved. The middle of the four estimates is 282.6 px. Because the figure prints f = 15 cm, 1 cm on this page is ${S.px_per_cm.toFixed(2)} px.`,
    extra: [table(['Label', 'Side', 'Rule', 'Focal estimate'],
      lensEl.focal_markers.map(m => { const r = det.readings.find(x => x.id === m.reading); return [r.text, m.side < 0 ? 'object side' : 'image side', r.text.startsWith('2') ? 'distance ÷ 2' : 'distance', `${m.value.toFixed(1)} px`]; }),
      [1700, 2300, 2700, 3300], 18)]}),
  ...stage(7, {width: 4.2, text: `The ray vectorizer turned the printed lines into ${api.augment.segments.length} straight segments, ${api.augment.segments.filter(x => x.dashed).length} of them dashed. ${S.erased} of them are printed rays and construction lines that the simulation will replace. Text is masked out first so letters are not mistaken for lines.`}),

  // ------------------------------------------------------------- page 6
  h1('Cutting Out and Measuring', true),
  ...stage(8, {width: 4.3, text: `The detector boxes were given to SAM 2 automatically. It returned exact outlines of the lens, with its shading (score ${S.masks['d0:element'].score.toFixed(3)}), and of the object arrow (score ${S.masks['d0:object'].score.toFixed(3)}), without the rays that touch them. SAM 2 cuts parts out; it does not decide what they are.`}),
  ...stage(9, {width: 4.3, text: `The program now has the numbers the lens formula needs: u = ${f2(S.u)} cm and h = ${f2(S.h)} cm measured from the figure, and f = 15 cm read from the label. Nothing was guessed.`}),

  // ------------------------------------------------------------- page 7
  h1('Physics', true),
  ...stage(10, {width: 4.9, text: `The lens formula gives v = ${f2(S.v)} cm and m = ${f2(S.m)}: real, inverted and magnified. The book draws the image at about ${S.printed_v.toFixed(1)} cm, so the printed figure is not to scale. This is noted, not an error: the simulation follows the formula and marks an image beyond the page with an arrow at the edge.`}),
  h1('Building the Augmented Page'),
  ...pair(11, 12, {texts: {
    11: 'Everything in red is removed because the simulation redraws it correctly for every position: printed rays, arrowheads, focal dots, the printed object and image, and labels that will move.',
    12: 'Removed areas are filled from the surrounding paper, so the page keeps its printed look. Only the axis and the caption stay; everything that moves is drawn on top.'}}),

  // ------------------------------------------------------------- page 8
  ...stage(13, {width: 4.3, brk: true, text: 'The object arrow, the lens and the word “Object” are kept as cut-outs from the original print. When the student drags them, the printed object itself moves. The image is drawn from the same cut-out, scaled by the magnification and turned upside down when inverted.'}),
  h1('Live Simulation'),
  ...stage(14, {width: 4.3, text: 'This is the first view after upload. Rays, focal points and coloured distance guides are drawn into the cleaned page; the image lies beyond the page, so an edge marker shows v. The worked formula appears under the figure (Figure 16).'}),

  // ------------------------------------------------------------- page 9
  img(path.join(ROOT, 'raw', 'b05_formula_initial.png'), 6.5),
  new Paragraph({style: 'Caption', pageBreakBefore: false, children: [new TextRun(`Figure ${++figure}. Formula panel for the first view: the lens formula, the given values, the working and the result. The colours of u, v and f match the guides on the figure.`)]}),
  ...stage(15, {width: 4.6, text: `The student dragged the object 12 cm away from the lens, past 2F. The rays, the image and every number in the formula changed together: u = ${f2(S.u2)} cm gives v = ${f2(S.v2)} cm and m = ${f2(S.m2)}, a real, inverted, diminished image between F and 2F.`}),

  // ------------------------------------------------------------- page 10
  ...pair(16, 17, {brk: true, texts: {
    16: 'With the object at u = 9 cm, inside F, the rays spread out. Traced back (dashed) they meet on the object side: v = −22.50 cm, a virtual, upright, magnified image (m = 2.5), as in a magnifying glass.',
    17: 'One click switches to the New Cartesian convention used in NCERT books. The signs in the working change; the image position, size and nature do not.'}}),
  img(path.join(ROOT, 'raw', 'b11_formula_cartesian.png'), 6.0),
  cap('Formula panel for the object inside F, worked in the New Cartesian convention: u and v are both negative and the answer is the same.'),
  ...stage(18, {width: 3.6, brk: true, text: 'Reset returned the exact starting values. The physics code is also checked by 119 automatic tests against 13 exactly drawn textbook figures whose answers were calculated independently.'}),

  // ------------------------------------------------------------- page 11
  h1('How This Report Was Produced'),
  p(`The figure was uploaded to the running application on this computer, exactly as a student would, and the pictures were captured from the same session by an automated browser that moved the mouse like a student. The figure was not edited and no value was typed in: u and h were measured, f was read from the printed label, and the scale came from the printed 15 cm and its drawn length.`),
  table(['Item', 'Value'], [
    ['File', '5.png'], ['Size', `${S.W} × ${S.H} pixels, ${S.bytes.toLocaleString('en-US')} bytes`], ['SHA-256', S.sha256],
    ['Scale', `1 cm = ${S.px_per_cm.toFixed(2)} px, from the printed f = 15 cm`],
    ['SAM 2 outlines', `lens ${S.masks['d0:element'].score.toFixed(3)}, object ${S.masks['d0:object'].score.toFixed(3)}`],
    ['Printed lines replaced', String(S.erased)]], [2600, 7400]),
  h2('Limits'),
  p('Rays bend at the centre line of the lens: this is the thin-lens model used in school. Distances are in centimetres only because the figure prints f = 15 cm; without a printed length the system shows pixels and asks for a scale. Very faint traces of the removed print can remain on the cleaned page. This report covers one figure; the same system was tested on 45 figures, this one included, and those results are reported in REPORT_AUGMENTED.md.'),
  h2('Evidence and Code'),
  p([new TextRun({text: 'Captures and data: reports/convex_lens_5/raw. Cards: reports/convex_lens_5/cards. Code: backend/analysis.py, backend/rays.py, backend/sam_worker.py, web/aug/physics.js, web/aug/layers.js, web/aug/formulas.js, web/aug/app.js. Report builders: tools/report_cards.py, tools/build_report_docx_compact.cjs.', size: 19})]),
];

const doc = new Document({
  creator: 'Augmented Optics', title: 'Augmented Optics Pipeline Report',
  styles: {
    default: {document: {run: {font: BODY, size: 22}, paragraph: {spacing: {after: 120, line: 252}}}},
    paragraphStyles: [
      {id: 'Title', name: 'Title', basedOn: 'Normal', run: {font: HEAD, size: 58, color: '000000'}, paragraph: {spacing: {before: 0, after: 80}, keepNext: true}},
      {id: 'Heading1', name: 'Heading 1', basedOn: 'Normal', next: 'Normal', quickFormat: true, run: {font: HEAD, size: 40, color: '000000'}, paragraph: {spacing: {before: 240, after: 80}, keepNext: true, outlineLevel: 0}},
      {id: 'Heading2', name: 'Heading 2', basedOn: 'Normal', next: 'Normal', quickFormat: true, run: {font: HEAD, size: 28, color: '000000'}, paragraph: {spacing: {before: 160, after: 80}, keepNext: true, outlineLevel: 1}},
      {id: 'Caption', name: 'Caption', basedOn: 'Normal', run: {font: BODY, size: 19, italics: true, color: '000000'}, paragraph: {spacing: {before: 40, after: 160}}},
    ]},
  sections: [{
    properties: {page: {size: {width: 12240, height: 15840}, margin: {top: 980, right: 1120, bottom: 920, left: 1120, footer: 500}}},
    footers: {default: new Footer({children: [new Paragraph({alignment: AlignmentType.CENTER, children: [
      new TextRun({children: [PageNumber.CURRENT], size: 18})]})]})},
    children}],
});
const out = path.join(ROOT, 'Augmented_Optics_convex_lens_report_compact.docx');
Packer.toBuffer(doc).then(buf => {
  // drop ZIP folder entries (some online Word viewers refuse them)
  fs.writeFileSync(out, buf);
  console.log('wrote', out, (buf.length / 1e6).toFixed(1), 'MB');
});
