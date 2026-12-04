# Local page-layout model

PP-DocLayout_plus-L, official ONNX export from PaddlePaddle. This checkpoint was
not fine-tuned in this change. It proposes document regions; physics components
and domains continue to use the existing separately configured detectors.

- Source: https://huggingface.co/PaddlePaddle/PP-DocLayout_plus-L_onnx
- Pinned revision: `feb74619326f634e0e883218598096a3733ad9f7`
- Model: 129,736,329 bytes; SHA-256
  `77afb2caa74dd13240d087d2eced91d7fcd2caebd16006a0a66162fc8707ff0e`.
- Preprocessing/class config SHA-256:
  `d60f782a16f96afb27e8280399899a94c3e9ffc694ffb2f913ea00af1c522f1e`.
- Input: RGB, cubic resize to 800 × 800, float32 divided by 255, CHW.
  `im_shape` is the resized shape; `scale_factor` maps output boxes back to the
  unresized page. Mean/std normalization is disabled by this model's config.
- Output: rows of class ID, score, x0, y0, x1, y1; 20 classes listed in the YAML.
- Runtime: existing ONNX Runtime CPU provider, configured inference thread count.
- Terms: Apache-2.0; `../licenses/PaddleOCR-Apache-2.0.txt`.

Install/restore explicitly with `.venv/Scripts/python.exe tools/fetch_layout_model.py`.
Serving a page never downloads weights or sends the page to a remote service.

The upstream document distribution includes Chinese and English. The local
Bangla validation is a small same-book diagnostic using coarse agent annotations,
not a guarantee of general Bangla or cross-book accuracy. Read
`docs/page-layout.md` for the measured application-level comparison and remaining
limitations. Raw layout scores are not calibrated probabilities of a correct crop.
