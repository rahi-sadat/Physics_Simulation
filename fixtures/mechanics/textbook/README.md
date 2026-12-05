# Public mechanics examples

The student-facing catalogue contains exactly three diagrams. These source images
are separate from the authored synthetic regression fixtures in the parent folder.
Each `.scene.json` is calibrated in the corresponding PNG's native coordinates.

| Example | Original artwork | Preparation |
| --- | --- | --- |
| Projectile | NCERT, Physics Part I, Class XI, Fig. 3.17, printed page 39, [Motion in a Plane](https://ncert.nic.in/textbook/pdf/keph103.pdf), PDF page 13 | Rendered at 3x; figure extracted from the page. The moving marker follows the measured cyan trajectory. |
| Block on an inclined plane | Owner-supplied photograph of a Bengali physics textbook, printed page 124, example 7.6 | Original figure and measured scene from the existing local extraction trace (`tmp/pipeline_report/02_figure.png`, `scene.json`). The image includes the printed 5 kg and 30 degree values. |
| Pendulum | NCERT, Physics Part II, Class XI, Fig. 13.17(a), printed page 270, [Oscillations](https://ncert.nic.in/textbook/pdf/keph206.pdf), PDF page 12 | Rendered at 3x; panel (a) extracted. The displaced blue bob and its string move; the lower blue point marks the mean position. |

NCERT artwork and its visible copyright markings remain NCERT's. The textbook
photograph was already supplied by the project owner. No generated replacement
artwork is used. Source captions, symbols, and watermarks are preserved in the crops.

The NCERT diagrams give symbolic quantities. Example launch speed, mass, and
pendulum length are explicitly marked as assumed in the scene, not claimed as OCR
readings. These prepared examples do not serve as evidence of upload recognition.

The homepage's `convex-lens.png` is the original NCERT Fig. 9.16(e) artwork already
recorded in `fixtures/optics/regression/sources.json`; `block-inclined-plane.png`
is a copy of the photographed block diagram here.
