# Public mechanics examples

The student-facing catalogue contains exactly three diagrams. These source images
are separate from the authored synthetic regression fixtures in the parent folder.
Each `.scene.json` is calibrated in the corresponding PNG's native coordinates.

| Example | Original artwork | Preparation |
| --- | --- | --- |
| Projectile | NCERT, Physics Part I, Class XI, Fig. 3.17, printed page 39, [Motion in a Plane](https://ncert.nic.in/textbook/pdf/keph103.pdf), PDF page 13 | Rendered at 3x; figure extracted from the page. The moving marker follows the measured cyan trajectory. |
| Block on an inclined plane | Owner-supplied photograph of a Bengali physics textbook, printed page 124, example 7.6 | Original figure and measured scene from the existing local extraction trace (`tmp/pipeline_report/02_figure.png`, `scene.json`). The image includes the printed 5 kg and 30 degree values. |
| Pendulum | Owner-supplied Bengali diagram of a simple pendulum (সরল দোলক), printed θ = 28° and L = 30 cm | Used as supplied at 1448x1086, not deskewed. Pivot, bob, string and ceiling were measured from the image. The printed θ and L are the scene's given values, and their labels are bound so they update live. The drawn string sits at about 25° from the drawn dashed vertical, not 28°, so the scene's angle offset keeps the drawn bob in place at t = 0. |

NCERT artwork and its visible copyright markings remain NCERT's. The textbook
photograph and the pendulum diagram were supplied by the project owner. Source
captions, symbols, and watermarks are preserved in the crops.

The NCERT diagram gives symbolic quantities, so the example launch speed is marked
as assumed in the scene. The pendulum's θ and L were typed in from its printed
labels, not read by OCR. Its mass is still assumed. These prepared examples do not serve as evidence of upload recognition.

The homepage's `convex-lens.png` is the original NCERT Fig. 9.16(e) artwork already
recorded in `fixtures/optics/regression/sources.json`; `block-inclined-plane.png`
is a copy of the photographed block diagram here.
