export type DomainId = "circuit" | "optics" | "mechanics" | "unknown";

export interface PageInfo {
  index: number;
  width: number;
  height: number;
  url: string;
}
export interface DocSummary {
  doc_id: string;
  name: string;
  source: "upload" | "phone";
  page_count: number;
  pages: PageInfo[];
}
export interface Figure {
  id: string;
  bbox: [number, number, number, number];
  domain: DomainId;
  label: string;
  confidence: number;
  scores: Record<string, number>;
  objects: Record<string, number>;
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

export async function uploadDoc(file: Blob, name: string): Promise<DocSummary> {
  const form = new FormData();
  form.append("image", file, name);
  return json(await fetch("/api/doc", { method: "POST", body: form }));
}

export async function getDoc(id: string): Promise<DocSummary> {
  return json(await fetch(`/api/doc/${id}`));
}

export async function findFigures(id: string, page: number): Promise<Figure[]> {
  const body = await json<{ figures: Figure[] }>(
    await fetch(`/api/doc/${id}/page/${page}/figures`, { method: "POST" }),
  );
  return body.figures;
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
