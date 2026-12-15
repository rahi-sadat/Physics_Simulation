// SPDX-License-Identifier: AGPL-3.0-only
import { preparedPageResult } from "../../shell/prepared-page";
import type { Scene } from "./types";
import { parseScene } from "./validate";
import type { AnalysisStepState } from "../../shell/analysis-ui";

export interface MechanicsResult {
  domain: "mechanics";
  provenance: "extracted" | "partial" | "unsupported";
  reason: string | null;
  scene: Scene;
  source_image: string;
  warnings: Scene["warnings"];
  timings: Record<string, number | null>;
  readiness?: {
    status: string;
    physics_supported: boolean;
    tentative?: boolean;
    assumptions?: { code: string; ref: string | null; message: string }[];
    issues: { code: string; message: string; path: string | null }[];
  };
  style_estimate?: {
    style: string;
    effective_style: string;
    confidence: number;
  };
  diagnostics?: {
    classical?: {
      accepted: boolean;
      assumed_candidate?: boolean;
      native_scale: number;
      reason: string;
      candidates: {
        pivot: [number, number];
        bob: { center: [number, number]; radius: number };
        confidence: number;
      }[];
    };
    recognition?: {
      method: string;
      model_status: string;
      model_reason?: string;
      summary?: RecognitionSummary;
    };
    recovered?: {
      id: string;
      type: string;
      bbox: [number, number, number, number];
      method: string;
      evidence: string[];
      warning: string;
    }[];
    interpretation?: {
      tentative: boolean;
      assumptions: { key: string; description: string; ref: string | null }[];
      reason: string | null;
    };
    stage_states?: Record<string, AnalysisStepState>;
    detections?: DetectionBox[];
    texts?: OCRReading[];
    evidence?: { relationships: EvidenceRelationship[] };
    figure_regions?: [number, number, number, number][];
    alternatives?: {
      archetype: string;
      score: number;
      violations: string[];
      surfaces: Record<string, string | null>;
      attachments: Record<string, [string, string]>;
      tentative?: boolean;
      assumptions?: { key: string; description: string; ref: string | null }[];
    }[];
  };
}
/** One honest line: which recogniser ran, checkpoint state and any fallback reason. */
export interface RecognitionSummary {
  method: string;
  model_status: string | null;
  checkpoint_status: string;
  checkpoint_path: string | null;
  fallback_reason: string | null;
}
export interface DetectionBox {
  id: string;
  type: string;
  bbox: [number, number, number, number];
  confidence: number;
  source?: string;
}
export interface OCRReading {
  text: string;
  bbox: number[];
  confidence?: number;
  source?: string;
  provenance?: string[];
  engine?: string;
  alternatives?: OCRReading[];
  rotation?: number;
  binding_eligible?: boolean;
}
export interface EvidenceRelationship {
  type: string;
  source: string;
  target: string;
  state: string;
  confidence: number;
}
export interface AnalysisProgress {
  stage: string;
  percent: number;
  elapsed_seconds: number;
  history?: string[];
  partial?: {
    source_image?: string;
    width?: number;
    height?: number;
    detections?: DetectionBox[];
    texts?: OCRReading[];
    stage_states?: AnalysisStepState[];
    scene_evidence?: Scene;
    relationships?: EvidenceRelationship[];
  };
}
export interface MechanicsAnalysisOptions {
  pendulumCandidate?: number;
  style?: "auto" | "printed" | "handwritten";
  useLabelReader?: boolean;
  figureRegion?: [number, number, number, number];
}

export function parseResult(input: unknown): MechanicsResult {
  const r = input as MechanicsResult;
  if (
    !r ||
    r.domain !== "mechanics" ||
    !["extracted", "partial", "unsupported"].includes(r.provenance) ||
    typeof r.source_image !== "string" ||
    !r.source_image.startsWith("data:image/png;base64,")
  )
    throw new Error("mech.invalid_analysis");
  const scene = parseScene(r.scene);
  if (scene.meta.provenance !== r.provenance)
    throw new Error("mech.invalid_analysis");
  return { ...r, scene };
}

/** One generation owns one job. Cancellation also rejects late successful responses. */
export class MechanicsAnalysis {
  private generation = 0;
  private controller?: AbortController;
  private job = "";
  constructor(private transport: typeof fetch = (...args) => fetch(...args)) {}
  cancel() {
    this.generation++;
    this.controller?.abort();
    const job = this.job;
    this.job = "";
    if (job)
      void this.transport(`/api/analyze/${encodeURIComponent(job)}`, {
        method: "DELETE",
      }).catch(() => {});
  }
  async start(
    file: File,
    lang: string,
    progress: (p: AnalysisProgress) => void | Promise<void>,
    options: MechanicsAnalysisOptions = {},
  ): Promise<MechanicsResult | null> {
    this.cancel();
    const token = this.generation,
      controller = new AbortController();
    this.controller = controller;
    const active = () =>
      token === this.generation && !controller.signal.aborted;
    const prepared = preparedPageResult(file);
    if (prepared && !options.figureRegion && options.pendulumCandidate === undefined) {
      const response = await this.transport(prepared, { method: "POST", signal: controller.signal });
      if (!response.ok) throw new Error("mech.analysis_failed");
      const result = await response.json();
      if (!active()) return null;
      if (typeof result.timings?.total === "number")
        document.dispatchEvent(new CustomEvent("page:analysis-duration", { detail: result.timings.total }));
      return parseResult(result);
    }
    const form = new FormData();
    form.append("image", file);
    form.append("domain", "mechanics");
    form.append("lang", lang);
    form.append("style", options.style ?? "auto");
    form.append("use_label_reader", String(options.useLabelReader === true));
    if (options.figureRegion)
      form.append("figure_region", JSON.stringify(options.figureRegion));
    if (options.pendulumCandidate !== undefined)
      form.append("pendulum_candidate", String(options.pendulumCandidate));
    const response = await this.transport("/api/analyze/start", {
      method: "POST",
      body: form,
      signal: controller.signal,
    });
    const received = await response.json();
    if (!response.ok)
      throw new Error(`mech.${received?.detail?.code ?? "analysis_failed"}`);
    if (!active()) {
      if (typeof received.job_id === "string")
        void this.transport(
          `/api/analyze/${encodeURIComponent(received.job_id)}`,
          { method: "DELETE" },
        ).catch(() => {});
      return null;
    }
    if (
      received.domain !== "mechanics" ||
      typeof received.job_id !== "string" ||
      !Array.isArray(received.stages)
    )
      throw new Error("mech.invalid_analysis");
    this.job = received.job_id;
    let hasImage = false;
    while (active()) {
      const poll = await this.transport(
        `/api/analyze/${encodeURIComponent(this.job)}?include_image=${!hasImage}`,
        { signal: controller.signal },
      );
      const job = await poll.json();
      if (!active()) return null;
      if (!poll.ok || job.error)
        throw new Error(
          `mech.${job?.error?.code ?? job?.detail?.code ?? "analysis_failed"}`,
        );
      if (typeof job.stage !== "string" || !Number.isFinite(job.percent))
        throw new Error("mech.invalid_analysis");
      await progress(job);
      if (!active()) return null;
      if (job.partial?.source_image && job.partial.width && job.partial.height)
        hasImage = true;
      if (job.result) {
        this.job = "";
        return parseResult(job.result);
      }
      await new Promise<void>((resolve) => {
        const done = () => {
          clearTimeout(timer);
          controller.signal.removeEventListener("abort", done);
          resolve();
        };
        const timer = setTimeout(done, 100);
        controller.signal.addEventListener("abort", done, { once: true });
      });
    }
    return null;
  }
}
