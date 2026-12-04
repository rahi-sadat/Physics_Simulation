"""Cached OCR processes with enforceable native-call deadlines and partial evidence."""

import atexit
import importlib
import json
import logging
import multiprocessing
import os
import threading
import time
from types import SimpleNamespace


class WorkerFailure(RuntimeError):
    def __init__(self, message, readings=()):
        super().__init__(message)
        self.readings = list(readings)


def _worker_main(connection, engine_name, config):
    """Own models only in this process, never also in the API process."""
    try:
        os.environ["CIRCUIT_THREADS"] = str(config["threads"])
        from .rapidocr_adapter import RapidOCRAdapter
        from .bangla_adapter import BanglaAdapter, local_reader
        from ..config import resolve_path
        from .router import Run

        if engine_name == "rapidocr":
            engine = RapidOCRAdapter(config.get("rapidocr"))
            engine.warmup()
        else:
            directory = config.get("bangla", {}).get("model_directory")
            reader = local_reader(str(resolve_path(directory)) if directory else None)
            engine = BanglaAdapter(config.get("bangla"), reader=reader)
        connection.send(("ready", None))
        while True:
            image, boxes, deadline, *operations = connection.recv()
            components = [SimpleNamespace(bbox=box) for box in boxes] if boxes else None
            diagnostics = {}
            run = Run(
                deadline,
                lambda: None,
                diagnostics,
                publish=lambda rows: connection.send(("partial", rows)),
            )
            try:
                readings = (
                    engine.recognize_line(image)
                    if operations == ["line"]
                    else engine.extract(image, run, components)
                )
                connection.send(("done", (readings, diagnostics)))
            except Exception as exc:
                connection.send(("error", f"{type(exc).__name__}: {exc}"))
    except (EOFError, BrokenPipeError, OSError):
        pass
    except Exception as exc:
        try:
            connection.send(("error", f"{type(exc).__name__}: {exc}"))
        except (EOFError, BrokenPipeError, OSError):
            pass
    finally:
        connection.close()


class OCRWorker:
    def __init__(self, name, config, target=None):
        self.name, self.config, self.target = name, config, target
        self.lock = threading.Lock()
        self.process = self.connection = None
        self.ready = False
        self.stopping = threading.Event()
        self.rewarming = None

    def _check_stopping(self):
        if self.stopping.is_set():
            raise RuntimeError("OCR worker is shutting down")

    def close(self):
        process, connection = self.process, self.connection
        self.process = self.connection = None
        self.ready = False
        if process is not None:
            if process.is_alive():
                process.terminate()
            process.join(timeout=0.15)
            if process.is_alive():
                process.kill()
                process.join(timeout=0.15)
            if not process.is_alive():
                process.close()
        if connection is not None:
            connection.close()

    def _start(self):
        if self.process is not None and self.process.is_alive():
            return
        self.close()
        context = multiprocessing.get_context("spawn")
        self.connection, child = context.Pipe()
        target = self.target or _worker_main
        if self.target is None and __package__.startswith("circuit_sim."):
            # A renamed source checkout uses bootstrap's package alias. Spawn
            # must import a physical package; installed distributions use the
            # canonical package instead. Both receive only arrays/plain boxes.
            try:
                target = importlib.import_module("backend.pipeline.ocr_hybrid.worker")._worker_main
            except ModuleNotFoundError:
                pass
        self.process = context.Process(
            target=target, args=(child, self.name, self.config), daemon=True
        )
        self.process.start()
        child.close()

    def _receive(self, deadline, check):
        while time.monotonic() < deadline:
            self._check_stopping()
            check()
            if self.connection.poll(min(0.025, max(0, deadline - time.monotonic()))):
                try:
                    return self.connection.recv()
                except (EOFError, OSError) as exc:
                    raise WorkerFailure("OCR process exited") from exc
            if not self.process.is_alive():
                raise WorkerFailure("OCR process exited")
        check()
        return "timeout", None

    def _ready(self, deadline, check):
        self._start()
        if self.ready:
            return True
        status, data = self._receive(deadline, check)
        if status == "ready":
            self.ready = True
            return True
        if status == "timeout":
            self.close()
            return False
        raise WorkerFailure(str(data))

    def warmup(self, timeout=60):
        with self.lock:
            try:
                self._check_stopping()
                if not self._ready(time.monotonic() + timeout, self._check_stopping):
                    raise TimeoutError(f"{self.name} model startup timed out")
            except BaseException:
                self.close()
                raise

    def rewarm(self):
        if self.stopping.is_set() or (self.rewarming and self.rewarming.is_alive()):
            return

        def prepare():
            try:
                self.warmup()
            except Exception as exc:
                logging.getLogger(__name__).warning("%s restart failed: %s", self.name, exc)

        self.rewarming = threading.Thread(
            target=prepare, name="ocr-rewarm-" + self.name, daemon=True
        )
        self.rewarming.start()

    def extract(self, image, components, run, *, line=False):
        readings = []
        acquired = False
        try:
            while run.available():
                if self.lock.acquire(timeout=min(0.025, max(0, run.deadline - time.monotonic()))):
                    acquired = True
                    break
            if not acquired or not self._ready(run.deadline, run.check):
                run.diagnostics["budget_exceeded"] = True
                run.diagnostics.setdefault("engine_timeouts", []).append(self.name)
                return readings
            boxes = [tuple(c.bbox) for c in components] if components else []
            message = (image, boxes, run.deadline)
            self.connection.send((*message, "line") if line else message)
            while True:
                status, data = self._receive(run.deadline, run.check)
                if status == "partial":
                    readings = data
                elif status == "done":
                    readings, diagnostics = data
                    if diagnostics.get("budget_exceeded"):
                        run.diagnostics["budget_exceeded"] = True
                        run.diagnostics.setdefault("engine_timeouts", []).append(self.name)
                    if diagnostics.get("work_limited"):
                        run.diagnostics.setdefault("engine_limits", []).append(self.name)
                    return readings
                elif status == "timeout":
                    run.diagnostics["budget_exceeded"] = True
                    run.diagnostics.setdefault("engine_timeouts", []).append(self.name)
                    self.close()
                    return readings
                else:
                    raise WorkerFailure(str(data), readings)
        except BaseException as exc:
            if acquired:
                self.close()
            if isinstance(exc, WorkerFailure):
                exc.readings = readings
            raise
        finally:
            if acquired:
                self.lock.release()


_registry = {}
_registry_lock = threading.Lock()
_next = {}


def pool_size(config):
    """OCR processes per engine. Several students' figures are read side by side."""
    value = os.getenv("CIRCUIT_OCR_WORKERS") or config.get("workers")
    if value is not None:
        return max(1, int(value))
    return max(1, min(3, (os.cpu_count() or 1) // 4))


def worker_for(name, config):
    from ..inference import thread_count

    size = pool_size(config)
    # The CPU is shared: each process gets its part of the thread budget.
    config = {**config, "threads": max(1, thread_count() // size)}
    serialized = json.dumps(config, sort_keys=True)
    with _registry_lock:
        previous = _registry.get(name)
        if previous is None or previous[0] != serialized:
            if previous:
                for old in previous[1]:
                    old.stopping.set()
                    with old.lock:
                        old.close()
            _registry[name] = (serialized, [OCRWorker(name, config) for _ in range(size)])
        pool = _registry[name][1]
        # Prefer an idle process; otherwise queue on the least recently chosen one.
        idle = next((w for w in pool if not w.lock.locked()), None)
        if idle is None:
            idle = pool[_next.setdefault(name, 0) % len(pool)]
            _next[name] += 1
        return idle


def selected_engine_names(config):
    """Keep inference, startup, and health aligned with the configured readers."""
    if config.get("bangla", {}).get("enabled", True):
        return ("rapidocr", "easyocr-bn")
    return ("rapidocr",)


def warm_hybrid(config):
    for name in selected_engine_names(config):
        worker_for(name, config).warmup()
        with _registry_lock:
            pool = list(_registry.get(name, (None, []))[1])
        for worker in pool:
            if not worker.ready:
                worker.warmup()


def close_workers():
    with _registry_lock:
        for _, pool in _registry.values():
            for worker in pool:
                worker.stopping.set()
        for _, pool in _registry.values():
            for worker in pool:
                with worker.lock:
                    worker.close()
        _registry.clear()


def worker_states():
    with _registry_lock:
        states = {}
        for name, (_, pool) in _registry.items():
            worker = pool[0]
            process = worker.process
            try:
                alive = bool(process and process.is_alive())
            except (ValueError, AssertionError):
                alive = False
            states[name] = (
                "ready"
                if worker.ready and alive
                else "warming"
                if alive or (worker.rewarming and worker.rewarming.is_alive())
                else "unavailable"
            )
        return states


atexit.register(close_workers)


class WorkerAdapter:
    def __init__(self, name, config):
        self.name, self.config = name, config

    def recognize_line(self, image, run):
        return worker_for(self.name, self.config).extract(image, None, run, line=True)

    def extract(self, image, run, components=None):
        worker = worker_for(self.name, self.config)
        try:
            return worker.extract(image, components, run)
        finally:
            if worker.process is None:
                worker.rewarm()
