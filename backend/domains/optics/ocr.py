# SPDX-License-Identifier: AGPL-3.0-only
from functools import lru_cache
@lru_cache(maxsize=2)
def local_engine(detector, recognizer, classifier, keys, threads):
    import onnxruntime as ort
    from rapidocr import RapidOCR, EngineType

    # A recognizer without embedded characters can otherwise trigger a dictionary
    # download even when all three model files exist. Verify before constructing.
    options = ort.SessionOptions()
    options.intra_op_num_threads = threads
    options.inter_op_num_threads = 1
    session = ort.InferenceSession(
        recognizer, sess_options=options, providers=["CPUExecutionProvider"]
    )
    if not session.get_modelmeta().custom_metadata_map.get("character") and not keys:
        raise ValueError("Recognizer lacks embedded characters; configure a local rec_keys_path")
    del session
    params = {
        "Det.model_path": detector,
        "Rec.model_path": recognizer,
        "Cls.model_path": classifier,
        "Det.engine_type": EngineType.ONNXRUNTIME,
        "Rec.engine_type": EngineType.ONNXRUNTIME,
        "Cls.engine_type": EngineType.ONNXRUNTIME,
        "EngineConfig.onnxruntime.intra_op_num_threads": threads,
        "EngineConfig.onnxruntime.inter_op_num_threads": 1,
        "EngineConfig.onnxruntime.use_cuda": False,
        "EngineConfig.onnxruntime.use_dml": False,
        "Global.log_level": "warning",
    }
    if keys:
        params["Rec.rec_keys_path"] = keys
    return RapidOCR(params=params)


def output_rows(output):
    """Normalize both output contracts inspected in the original provider."""
    if hasattr(output, "txts"):
        boxes = output.boxes if getattr(output, "boxes", None) is not None else []
        texts = output.txts if output.txts is not None else []
        scores = output.scores if output.scores is not None else []
        return list(zip(boxes, texts, scores))
    if isinstance(output, tuple) and len(output) == 2:
        return output[0] or []
    return output or []




