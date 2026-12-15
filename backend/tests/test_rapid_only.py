# SPDX-License-Identifier: AGPL-3.0-only
"""Rapid-only startup, health, batching, and native orientation regressions."""

import json
import time
from types import SimpleNamespace

import numpy as np
import pytest

from circuit_sim.backend.pipeline.ocr_hybrid import worker
from circuit_sim.backend.pipeline.ocr_hybrid.normalize import record
from circuit_sim.backend.pipeline.ocr_hybrid.rapidocr_adapter import RapidOCRAdapter
from circuit_sim.backend.pipeline.ocr_hybrid.router import MultiOCRRouter, Run


def test_disabled_bengali_reader_is_neither_warmed_nor_run(monkeypatch):
    calls = []
    config = {"bangla": {"enabled": False}}
    monkeypatch.setattr(
        worker,
        "worker_for",
        lambda name, cfg: SimpleNamespace(warmup=lambda: calls.append(name)),
    )
    worker.warm_hybrid(config)
    assert calls == ["rapidocr"]
    deadline = time.monotonic() + 5

    class Primary:
        name = "rapidocr"

        def extract(self, image, run, components):
            assert deadline - 0.1 < run.deadline <= deadline
            return [record("12 V", [[5, 5], [40, 5], [40, 20], [5, 20]], 0.95, self.name)]

    class Bangla:
        name = "easyocr-bn"

        def extract(self, *args):
            pytest.fail("Disabled EasyOCR reader ran")

    diagnostics = {}
    rows, warnings = MultiOCRRouter(config, Primary(), Bangla()).extract(
        np.full((50, 60, 3), 255, np.uint8),
        diagnostics=diagnostics,
        deadline=deadline,
        check=lambda: None,
    )
    assert rows[0]["text"] == "12 V"
    assert warnings == []
    assert [s["stage"] for s in diagnostics["stages"]] == ["rapidocr"]


@pytest.mark.parametrize("state,expected", [("ready", "ready"), ("unavailable", "unavailable")])
def test_health_requires_only_the_enabled_reader(monkeypatch, state, expected):
    from circuit_sim.backend.app import main

    monkeypatch.setattr(main, "model_state", {"ocr_backend": "hybrid", "ocr": "ready"})
    monkeypatch.setattr(
        main,
        "load_config",
        lambda: {
            "ocr": {"bangla": {"enabled": False}},
            "detector": {"weights": __file__},
        },
    )
    monkeypatch.setattr(
        worker,
        "worker_states",
        lambda: {
            "rapidocr": state,
            "easyocr-bn": "unavailable",
        },
    )
    health = main.health()
    assert health["ocr"] == expected
    assert health["ocr_engines"] == {"rapidocr": state}


def test_batched_readings_preserve_crop_order_angles_and_bounded_retry():
    polygons = [
        [[20, 10], [30, 10], [30, 90], [20, 90]],
        [[40, 20], [90, 20], [90, 40], [40, 40]],
    ]
    calls, snapshots = [], []

    class Engine:
        def __call__(self, image, **flags):
            calls.append(flags)
            if flags["use_det"]:
                return SimpleNamespace(boxes=polygons)
            assert flags == {"use_det": False, "use_cls": False, "use_rec": True}
            return SimpleNamespace(txts=["6 Ω"], scores=[0.93])

        def cls_and_rotate(self, crops):
            calls.append("batch classify")
            assert [c.shape[:2] for c in crops] == [(10, 80), (20, 50)]
            return crops, SimpleNamespace(cls_res=[("180", np.float32(0.99)), ("0", 0.99)])

        def recognize_txt(self, crops):
            calls.append("batch recognize")
            return SimpleNamespace(txts=["U9=", "10 Ω"], scores=[0.72, 0.98])

    run = Run(time.monotonic() + 5, lambda: None, {}, lambda rows: snapshots.append(len(rows)))
    rows = RapidOCRAdapter({"mode": "batched", "max_retry_regions": 1}, Engine()).extract(
        np.full((120, 120, 3), 255, np.uint8),
        run,
    )
    assert [r["text"] for r in rows] == ["U9=", "10 Ω", "6 Ω"]
    assert [r["rotation"] for r in rows] == [270, 0, 90]
    assert rows[2]["bbox"] == [20, 10, 30, 90]
    assert snapshots == [2, 3]
    assert len(calls) == 4
    json.dumps(rows)


def test_batched_classifier_deadline_prevents_starting_recognition():
    run = Run(time.monotonic() + 5, lambda: None, {})

    class Engine:
        def __call__(self, image, **flags):
            return SimpleNamespace(boxes=[[[5, 5], [40, 5], [40, 20], [5, 20]]])

        def cls_and_rotate(self, crops):
            run.deadline = 0
            return crops, SimpleNamespace(cls_res=[("0", 0.99)])

        def recognize_txt(self, crops):
            pytest.fail("Recognition started after the deadline")

    rows = RapidOCRAdapter({"mode": "batched"}, Engine()).extract(
        np.full((50, 60, 3), 255, np.uint8),
        run,
    )
    assert rows == []
    assert run.diagnostics["budget_exceeded"]


def test_warmup_runs_all_lazy_model_stages():
    calls = []

    def engine(image, **flags):
        calls.append(flags)
        assert np.count_nonzero(image < 128)

    RapidOCRAdapter(engine=engine).warmup()
    assert calls == [{"use_det": True, "use_cls": True, "use_rec": True}]


def test_short_focused_retry_can_recover_a_voltage_without_full_region_ocr(monkeypatch):
    from circuit_sim.backend.domains.circuit import value_recovery
    from circuit_sim.backend.pipeline.netlist import Value
    from circuit_sim.backend.tests.test_wire_round3 import diagram

    image, cs, _ = diagram()
    source = cs[1]
    source.value = Value(unit="V")
    box = (230, 169, 300, 195)
    monkeypatch.setattr(value_recovery, "label_windows", lambda *args: [box])
    monkeypatch.setattr(
        worker.WorkerAdapter,
        "recognize_line",
        lambda *args: [record("E=24V", [[0, 0], [70, 0], [70, 26], [0, 26]], 0.99, "rapidocr")],
    )
    monkeypatch.setattr(
        worker.WorkerAdapter,
        "extract",
        lambda *args: pytest.fail("A full-region OCR pass ran in a short crop retry"),
    )
    texts = []
    assert value_recovery.recover(image, [source], texts, time.monotonic() + 0.4) == 1
    assert texts[0]["text"] == "E=24V"
    assert texts[0]["bbox"] == list(box)
    assert texts[0]["recovered_for"] == "V1"


@pytest.mark.parametrize(
    "enabled,options,expected",
    [
        (False, {"lang": "bn"}, False),
        (True, {"lang": "bn"}, True),
        (True, {"lang": "en"}, False),
        (False, {"lang": "bn", "bengali": True}, True),
    ],
)
def test_optics_interface_language_does_not_reenable_disabled_ocr(
    monkeypatch, enabled, options, expected
):
    from circuit_sim.backend.core import config
    from circuit_sim.backend.domains.optics import OpticsDomain, analysis

    monkeypatch.setattr(config, "load_config", lambda: {"ocr": {"bangla": {"enabled": enabled}}})
    monkeypatch.setattr(analysis, "analyze", lambda image, report, bengali: {"bengali": bengali})
    result = OpticsDomain().analyze(np.full((30, 30, 3), 255, np.uint8), options)
    assert result["bengali"] is expected
