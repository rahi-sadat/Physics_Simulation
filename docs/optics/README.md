# Optics Simulation

Local Windows workspace for turning textbook diagrams into editable, source-aligned ray simulations.

```powershell
cd D:\optics-simulation\optics-sim
.\setup.ps1
.\run.ps1
```

Open http://127.0.0.1:8765 for the **augmented view**: choose a figure from the built-in textbook library (`textbook_diagrams/`) or upload a diagram. The printed object, lens or mirror becomes draggable inside the page itself, the image is re-formed from the printed object, and the worked formula (lens/mirror formula, Snell's law, slab shift, prism deviation) updates live at the bottom. Both real-is-positive (NCTB) and New Cartesian conventions are available. See REPORT_AUGMENTED.md.

The previous editor is still available at http://127.0.0.1:8765/classic.html. Upload a diagram. Drag the object tip or optical center and use the inspector to change focal length, object distance, or height. The source-opacity control makes it easier to see the calculated rays over a printed construction. Zoom and use the viewport scrollbars to pan. Reset restores the recognized scene.

If a diagram is incomplete, choose an optical family and use the placement buttons. For a prism, place any missing vertices and incident-ray points, then enter both medium indices. For a plane interface or parallel slab, place the source and incidence point. The slab also needs its thickness in pixels. Enable Bengali OCR before uploading to run the local Bengali recognizer on detected text regions.

## Implementation

- Our earlier prototype supplied the Ultralytics checkpoint, optical geometry, focal-label projection, and JavaScript physics engines.
- Circuit-Sim supplied RapidOCR's local ONNX initialization and the distance/confidence assignment pattern. This implementation assigns optical roles with global matching and preserves unmatched readings.
- Physimu supplied the staged analysis job manager and the separation between observations, editable scene, and runtime simulation.

The API binds to localhost. Runtime uses local model files and browser-side physics. Setup installs dependencies. The supplied checkpoint is copied to models/optics.pt and can be overridden through OPTICS_MODEL. Its 960-pixel detection class list is in models/data.yaml.

Scene version 1 records source width and height and a list of optical elements. Element centers, arrow positions, apertures, focal length and offsets are native diagram pixels. The image coordinate system has positive x right and positive y down. The lens and mirror adapter transforms into a principal-axis frame with positive object distance on either incident side, signed image distance, and positive focal length for converging optics. Printed physical measurements retain their independent OCR units.

Typical lens and mirror diagrams can start solving automatically once the object and focal geometry are available. The solver supports thin lenses, paraxial spherical mirrors, plane mirrors, plane refraction, parallel slabs and triangular prisms. Scenes with missing inputs remain editable. Slab geometry is manually placed, and prism vertices and ray direction can require correction. Each selected element runs independently.

Run the engine and scene-adapter tests with `npm.cmd test`. See the evaluation directory for per-image detections, OCR, association, geometry, compiled scenes and stage timings.

Regenerate the mathematically exact textbook figures with `.venv\Scripts\python.exe tools\make_textbook_diagrams.py`. Browser acceptance tests for the augmented view: `tests/augmented_browser.cjs` (all library figures) and `tests/augmented_upload.cjs` (real scans through the detector), both driven by Playwright with `OPTICS_BROWSER_MODULE` pointing at a Playwright install.
