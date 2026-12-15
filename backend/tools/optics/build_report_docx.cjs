// SPDX-License-Identifier: AGPL-3.0-only
// Teacher report (Word) for the convex-lens figure, in the style of the Circuit v2 reports.
// node tools/build_report_docx.cjs [docx module path]
const fs = require('node:fs');
const path = require('node:path');
const docx = require(process.argv[2] || 'docx');
const {Document, Packer, Paragraph, TextRun, ImageRun, HeadingLevel, AlignmentType, Table, TableRow, TableCell,
  WidthType, ShadingType, BorderStyle, LevelFormat, PageBreak, Footer, PageNumber} = docx;

const ROOT = path.join(__dirname, '..', 'reports', 'convex_lens_5');
const {stages, summary: S} = JSON.parse(fs.readFileSync(path.join(ROOT, 'stages_text.json'), 'utf8'));
const CONTENT = 10224;                     // US Letter minus 0.7" side margins, in DXA
const IMG_W = 680;                         // px at 96 dpi = full content width
const NAVY = '17365D', SOFT = 'F1F5F9', GREY = 'CBD5E1';
const STATUS = {PASSED: '16803C', NOTE: 'B45309', ASSUMED: '1D4ED8'};
const f2 = x => (Math.round(x * 100) / 100).toFixed(2);

const png = file => {
  const data = fs.readFileSync(file);
  return {data, w: data.readUInt32BE(16), h: data.readUInt32BE(20)};
};
const image = (file, width = IMG_W) => {
  const p = png(file);
  return new Paragraph({alignment: AlignmentType.CENTER, spacing: {before: 80, after: 60}, keepNext: true,
    children: [new ImageRun({type: 'png', data: p.data, transformation: {width, height: Math.round(width * p.h / p.w)},
      altText: {title: path.basename(file), description: path.basename(file), name: path.basename(file)}})]});
};
const para = (runs, opts = {}) => new Paragraph({spacing: {after: 140, line: 276}, ...opts,
  children: (Array.isArray(runs) ? runs : [runs]).map(r => (typeof r === 'string' ? new TextRun(r) : r))});
const bold = t => new TextRun({text: t, bold: true});
const caption = t => new Paragraph({style: 'Caption', children: [new TextRun(t)]});
const bullet = t => new Paragraph({numbering: {reference: 'bullets', level: 0}, spacing: {after: 60}, children: [new TextRun(t)]});
const h1 = (t, pageBreak = false) => new Paragraph({heading: HeadingLevel.HEADING_1, pageBreakBefore: pageBreak, children: [new TextRun(t)]});
const h2 = t => new Paragraph({heading: HeadingLevel.HEADING_2, children: [new TextRun(t)]});

function table(headers, rows, widths) {
  const border = {style: BorderStyle.SINGLE, size: 4, color: GREY};
  const borders = {top: border, bottom: border, left: border, right: border};
  const cell = (text, w, header, shade) => new TableCell({
    width: {size: w, type: WidthType.DXA}, borders,
    shading: {fill: header ? NAVY : shade ? SOFT : 'FFFFFF', type: ShadingType.CLEAR, color: 'auto'},
    margins: {top: 70, bottom: 70, left: 110, right: 110},
    children: [new Paragraph({children: [new TextRun({text, bold: header, color: header ? 'FFFFFF' : '000000', size: 20})]})]});
  return new Table({width: {size: CONTENT, type: WidthType.DXA}, columnWidths: widths,
    rows: [new TableRow({tableHeader: true, children: headers.map((t, i) => cell(t, widths[i], true))}),
      ...rows.map((r, k) => new TableRow({children: r.map((t, i) => cell(String(t), widths[i], false, k % 2 === 1))}))]});
}

const children = [];
const add = (...xs) => children.push(...xs);

// ------------------------------------------------------------- opening pages
add(new Paragraph({style: 'Title', children: [new TextRun('Augmented Optics: how the convex-lens figure becomes a live simulation')]}),
  new Paragraph({style: 'Subtitle', children: [new TextRun('Stage-by-stage report for “Fig. 5 Image Formation by a Convex Lens”, prepared 19 November 2026')]}),
  para(`This report follows one textbook figure (${S.W} × ${S.H} pixels) through the Augmented Optics system, from the moment it is uploaded to the moment a student drags the printed object and watches the image and the lens formula change. It contains ${stages.length} stage pages. Every picture is a real capture from this run, and every number can be checked by hand with the lens formula.`),
  para([bold('Main finding. '), `The system recognised the lens, the object and all the labels, read the printed focal length (f = 15 cm), and built a working simulation inside the figure with no manual help. The lens formula places the image at v = ${f2(S.v)} cm, while the book draws it at about ${S.printed_v.toFixed(1)} cm: the printed figure is a sketch, not drawn to scale. The simulation follows the formula and says so on the page.`]),
  image(path.join(ROOT, 'raw', 's01_input.png'), 560),
  caption('The input figure exactly as uploaded. It is enlarged here only for reading.'),
  new Paragraph({heading: HeadingLevel.HEADING_2, pageBreakBefore: true, children: [new TextRun('What happens, in one line per step')]}),
  table(['Stage', 'What the computer does', 'Result'],
    stages.map(s => [String(s.num).padStart(2, '0'), s.title, s.status]), [900, 7524, 1800]),
  para(''),
  h2('How to read the stage pages'),
  para('Each stage has a picture card. The dark bar gives the stage number and name. The coloured badge gives the result: PASSED means the step worked as intended; NOTE marks something the teacher should know (here, that the book figure is not to scale). The short points beside the picture are repeated under it, followed by a plain-language explanation and the names of the saved evidence files.'),
  h1('The physics, checked by hand', true),
  para('The simulation uses the lens formula taught in school, in the real-is-positive form used in NCTB textbooks (a converging lens has positive f, a real image has positive v):'),
  para([bold('1/u + 1/v = 1/f      and      m = −v/u = h′/h')], {alignment: AlignmentType.CENTER}),
  para(`From the figure: u = ${f2(S.u)} cm (measured), h = ${f2(S.h)} cm (measured), f = 15 cm (printed).`),
  para(`1/v = 1/f − 1/u = 1/15 − 1/${f2(S.u)} = ${(1 / S.v).toFixed(4)} cm⁻¹, so v = ${f2(S.v)} cm.`),
  para(`m = −v/u = −${f2(S.v)}/${f2(S.u)} = ${f2(S.m)}, so h′ = m × h = ${f2(S.m)} × ${f2(S.h)} = ${f2(S.hp)} cm.`),
  para('The positive v means a real image on the far side of the lens; the negative m means it is inverted and |m| > 1 means it is magnified. This matches the rule “object between F and 2F gives a real, inverted, magnified image beyond 2F”.'),
  table(['Quantity', 'As printed in the book', 'Simulation (as uploaded)', 'After dragging beyond 2F', 'Object inside F'],
    [['Object distance u', `${f2(S.u)} cm`, `${f2(S.u)} cm`, `${f2(S.u2)} cm`, '9.00 cm'],
      ['Image distance v', `about ${S.printed_v.toFixed(1)} cm`, `${f2(S.v)} cm`, `${f2(S.v2)} cm`, '−22.50 cm'],
      ['Magnification m', '—', f2(S.m), f2(S.m2), '+2.50'],
      ['Image', 'real, inverted', 'real, inverted, magnified', 'real, inverted, diminished', 'virtual, upright, magnified']],
    [1900, 2000, 2108, 2108, 2108]),
  caption('Every simulated value follows from the formula above; the teacher can recompute any column with a calculator.'),
  h2('Why the printed image is in a different place'),
  para(`With the printed f = 15 cm and the object where the book draws it, the formula puts the image at ${f2(S.v)} cm. The book draws it at about ${S.printed_v.toFixed(1)} cm, which would need f ≈ 13.4 cm. Textbook figures are often drawn to show the idea, not to scale. The simulation does not copy the drawing: it always computes the image from the formula. When the image falls outside the page, an arrow at the edge of the figure shows where it is.`),
  h2('Words used in this report'),
  table(['Word', 'Meaning in simple terms'],
    [['Detector (YOLO)', 'A trained program that draws a box around each optical part it recognises (lens, object arrow, image arrow).'],
      ['Confidence score', 'How sure the detector is, from 0 to 1. It is not a measured accuracy.'],
      ['OCR', 'Optical character recognition: the program that reads printed text such as “f = 15 cm” or “2F”.'],
      ['Ray vectorizer', 'Turns the printed lines of the figure into straight segments, including dashed lines.'],
      ['SAM 2', 'Segment Anything 2: given a box, it returns the exact pixels of the object inside. It cuts parts out; it does not name them.'],
      ['Inpainting', 'Filling a removed area with the colour of the paper around it.'],
      ['Sprite', 'A cut-out piece of the original print (here the object, the lens and a label) that can be moved.'],
      ['Pixel (px)', 'One dot of the picture. The scale turns pixels into centimetres.']],
    [2300, 7924]));

// ------------------------------------------------------------- stage pages
for (const s of stages) {
  add(h1(`Stage ${String(s.num).padStart(2, '0')} ${s.title}`, true),
    new Paragraph({spacing: {after: 120}, children: [new TextRun({text: 'Result: ', bold: true}),
      new TextRun({text: s.status, bold: true, color: STATUS[s.status]})]}),
    image(path.join(ROOT, 'cards', s.image), s.extra ? 520 : IMG_W),
    caption(s.caption),
    para([bold('In simple words. '), s.plain]),
    ...s.bullets.map(bullet));
  if (s.extra) add(image(path.join(ROOT, 'cards', s.extra[0]), 640), caption(s.extra[1]));
  add(para([new TextRun({text: 'Evidence files: ', bold: true}), new TextRun({text: s.evidence, font: 'Consolas', size: 18})]));
}

// ------------------------------------------------------------- method and limits
const t = S.timings;
add(h1('How this report was produced', true),
  para(`The figure was uploaded to the running Augmented Optics application on this computer, the same way a student would. The analysis (detection, text reading, ray vectorizing and SAM 2 cut-outs) took ${S.elapsed.toFixed(1)} seconds: detection ${t.detect.toFixed(1)} s, text reading ${t.ocr.toFixed(1)} s, ray vectorizer ${t.vectorize.toFixed(1)} s, SAM 2 ${t.segment.toFixed(1)} s on the graphics card. The browser pictures were captured from the same application with an automated browser that moved the mouse exactly as a student would.`),
  para('The figure itself was not edited, and no value was typed in by hand: the object distance and height were measured from the picture, the focal length was read from the printed label, and the scale came from the printed 15 cm and its drawn length. No AI language model or chatbot was used at any stage.'),
  h2('Input identity'),
  table(['Item', 'Value'],
    [['File', '5.png'], ['Size', `${S.W} × ${S.H} pixels, ${S.bytes.toLocaleString('en-US')} bytes`], ['SHA-256', S.sha256],
      ['Scale', `1 cm = ${S.px_per_cm.toFixed(2)} px (from the printed f = 15 cm)`],
      ['SAM 2 masks', `lens ${S.masks['d0:element'].score.toFixed(3)}, object ${S.masks['d0:object'].score.toFixed(3)}`],
      ['Printed rays replaced', String(S.erased)]], [2300, 7924]),
  h2('Limits'),
  bullet('The rays bend at the centre line of the lens: this is the thin-lens model used in school, not a thick-lens calculation.'),
  bullet('Distances are only in centimetres because the figure prints f = 15 cm. Without a printed length, the system shows pixels and asks for a scale.'),
  bullet('Very small or very faint traces of the removed print can remain where the page was cleaned.'),
  bullet('This report covers one figure. The same system was tested on 45 figures, this one included; results vary with figure quality and are reported in REPORT_AUGMENTED.md.'),
  h2('Evidence and code'),
  para([new TextRun({text: 'Captures and data: reports/convex_lens_5/raw (stages.json, api_result.json, browser.json and all stage pictures).', font: 'Consolas', size: 18})]),
  para([new TextRun({text: 'Code: backend/analysis.py, backend/rays.py, backend/sam_worker.py, web/aug/physics.js, web/aug/layers.js, web/aug/formulas.js, web/aug/app.js.', font: 'Consolas', size: 18})]),
  para([new TextRun({text: 'Report builders: tools/report_capture.py, tools/report_capture_api.py, tools/report_capture_browser.cjs, tools/report_cards.py, tools/build_report_docx.cjs.', font: 'Consolas', size: 18})]));

const doc = new Document({
  creator: 'Augmented Optics', title: 'Augmented Optics: convex-lens figure report',
  styles: {
    default: {document: {run: {font: 'Calibri', size: 22}}},
    paragraphStyles: [
      {id: 'Title', name: 'Title', basedOn: 'Normal', run: {font: 'Calibri', size: 52, color: '000000'}, paragraph: {spacing: {before: 0, after: 240}, keepNext: true}},
      {id: 'Subtitle', name: 'Subtitle', basedOn: 'Normal', run: {font: 'Calibri', size: 24, color: '334155'}, paragraph: {spacing: {before: 0, after: 200}, keepNext: true}},
      {id: 'Heading1', name: 'Heading 1', basedOn: 'Normal', next: 'Normal', quickFormat: true, run: {font: 'Calibri', size: 34, bold: true, color: '000000'}, paragraph: {spacing: {before: 0, after: 140}, keepNext: true, outlineLevel: 0}},
      {id: 'Heading2', name: 'Heading 2', basedOn: 'Normal', next: 'Normal', quickFormat: true, run: {font: 'Calibri', size: 26, bold: true, color: '000000'}, paragraph: {spacing: {before: 240, after: 120}, keepNext: true, outlineLevel: 1}},
      {id: 'Caption', name: 'Caption', basedOn: 'Normal', run: {font: 'Calibri', size: 19, italics: true, color: '334155'}, paragraph: {spacing: {before: 0, after: 160}}},
    ]},
  numbering: {config: [{reference: 'bullets', levels: [{level: 0, format: LevelFormat.BULLET, text: '•', alignment: AlignmentType.LEFT,
    style: {paragraph: {indent: {left: 540, hanging: 270}}}}]}]},
  sections: [{
    properties: {page: {size: {width: 12240, height: 15840}, margin: {top: 936, right: 1008, bottom: 936, left: 1008, footer: 432}}},
    footers: {default: new Footer({children: [new Paragraph({alignment: AlignmentType.RIGHT, children: [
      new TextRun({text: 'Augmented Optics · convex-lens figure report · page ', size: 16, color: '64748B'}),
      new TextRun({children: [PageNumber.CURRENT], size: 16, color: '64748B'})]})]})},
    children}],
});
const out = path.join(ROOT, 'Augmented_Optics_convex_lens_report.docx');
Packer.toBuffer(doc).then(buf => { fs.writeFileSync(out, buf); console.log('wrote', out, (buf.length / 1e6).toFixed(1), 'MB'); });
