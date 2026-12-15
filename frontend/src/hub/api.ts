// SPDX-License-Identifier: AGPL-3.0-only
export type DomainId = "circuit" | "optics" | "mechanics" | "unknown";

export interface PageInfo {
  thumbnail?: string;
  index: number;
  width: number;
  height: number;
  url: string;
}
export interface DocSummary {
  doc_id: string;
  name: string;
  source: "upload" | "phone";
  total_pages?: number;
  page_count: number;
  pages: PageInfo[];
}
export interface Figure {
  id: string;
  bbox: [number, number, number, number];
  domain: DomainId;
  label: string;
  confidence: number;
  seconds?: number; // Page detection time on earlier servers.
  figure_confidence?: number | null;
  layout_source?: string;
  layout_warning?: string;
  scores: Record<string, number>;
  objects: Record<string, number>;
  prepare_url?: string;
  review_reason?: string;
  crop_url: string;
  analysis_url?: string;
}

async function json<T>(response: Response): Promise<T> {
  const body = await response.json().catch(() => ({}));
  if (!response.ok) {
    const code = body?.detail?.code || `http_${response.status}`;
    throw new Error(code);
  }
  return body as T;
}

export async function uploadDoc(file: Blob, name: string, progress?: (message: string) => void): Promise<DocSummary> {
  const form = new FormData();
  form.append("image", file, name);
  if (!progress) return json(await fetch("/api/doc", { method: "POST", body: form }));
  return new Promise((resolve, reject) => {
    const request = new XMLHttpRequest();
    request.open("POST", "/api/doc");
    request.responseType = "json";
    request.upload.onprogress = (event) => {
      if (event.lengthComputable) progress(`Uploading ${name} - ${Math.round(100 * event.loaded / event.total)}%`);
    };
    request.upload.onload = () => progress(`Opening ${name}...`);
    request.onerror = () => reject(new Error("network"));
    request.onload = () => {
      if (request.status >= 200 && request.status < 300 && request.response?.doc_id) resolve(request.response);
      else reject(new Error(request.response?.detail?.code || "undecodable"));
    };
    request.send(form);
  });
}

export async function getDoc(id: string): Promise<DocSummary> {
  return json(await fetch(`/api/doc/${id}`));
}

export async function findFigures(id: string, page: number) {
  const restartMessage = "Restart the app to load its update, then reopen this page.";
  const response = await fetch("/api/page-detector", { cache: "no-store" });
  if (!response.ok) throw new Error(restartMessage);
  const detector = await json<{ detector_version?: number }>(response);
  if (detector.detector_version !== 5) throw new Error(restartMessage);
  const body = await json<{ figures: Figure[]; detection_seconds?: number; detector_version?: number }>(
    await fetch(`/api/doc/${id}/page/${page}/figures`, { method: "POST" }),
  );
  if (body.detector_version !== detector.detector_version) throw new Error(restartMessage);
  return { figures: body.figures, detectionSeconds: body.detection_seconds ?? body.figures[0]?.seconds };
}

export async function phoneSession(): Promise<{
  token: string;
  url: string;
  lan_enabled: boolean;
  expires_seconds: number;
}> {
  return json(await fetch("/api/phone/session", { method: "POST" }));
}

export async function phoneInbox(token: string, after: number) {
  return json<{ items: { doc_id: string; name: string }[]; next: number }>(
    await fetch(`/api/phone/${token}/inbox?after=${after}`),
  );
}

export const DOMAIN_LABEL: Record<DomainId, string> = {
  circuit: "Electric circuit",
  optics: "Ray optics",
  mechanics: "Mechanics",
  unknown: "Unrecognised",
};

export function domainUrl(domain: DomainId, src: string, name: string) {
  const q = `embed=overlay&src=${encodeURIComponent(src)}&name=${encodeURIComponent(name)}`;
  if (domain === "optics") return `/optics/index.html?${q}`;
  return `/lab.html?domain=${domain}&${q}`;
}

export const ERRORS: Record<string, string> = {
  too_large: "That file is over 20 MB. Try a smaller photo or export fewer PDF pages.",
  too_many_pixels: "That image is too large to analyse. Try a photo under 24 megapixels.",
  undecodable: "That file could not be opened as an image or PDF.",
  too_small: "That image is too small to read a diagram from.",
  expired: "This page has expired. Upload it again.",
};
