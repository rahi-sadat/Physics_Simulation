// SPDX-License-Identifier: AGPL-3.0-only
// A lesson is an ordered set of pages, each one a live figure captured from the page
// explorer with the teacher's (or student's) own words around it. Everything a page
// needs travels inside it (images as data URLs), so a lesson works as one offline file.

export type LessonDomain = "circuit" | "mechanics" | "optics";

export interface LessonQuestion {
  /** Asked before the simulation is shown: predict, then observe, then explain. */
  prompt: string;
  /** Shown after the student commits to a prediction. Optional. */
  answer: string;
}

export interface LessonPage {
  id: string;
  domain: LessonDomain;
  title: string;
  notes: string;
  question: LessonQuestion | null;
  /** What the figure looked like when captured (JPEG data URL). */
  snapshot: string;
  readouts: string[];
  /** Circuit {kind:"circuit", net}, optics {kind:"optics", e, ...} or a mechanics project. */
  document: unknown;
  /** Axes the explore graph opens on, if the author chose them. */
  graph?: { input?: string; output?: string };
}

export interface Lesson {
  format: "living-physics-lesson";
  version: 1;
  id: string;
  title: string;
  author: string;
  created: string;
  updated: string;
  lang: "en" | "bn";
  /** Where the full app lives, for "open live" links from an offline copy. */
  origin: string;
  pages: LessonPage[];
}

export const uid = () =>
  (crypto.randomUUID?.() ?? Math.random().toString(36).slice(2) + Date.now().toString(36)).slice(0, 18);

export function newLesson(title = "Untitled lesson"): Lesson {
  const now = new Date().toISOString();
  return {
    format: "living-physics-lesson",
    version: 1,
    id: uid(),
    title,
    author: "",
    created: now,
    updated: now,
    lang: "en",
    origin: typeof location !== "undefined" ? location.origin : "",
    pages: [],
  };
}

/** Accept only well-formed lessons (files are opened from anywhere). */
export function parseLesson(value: unknown): Lesson {
  const l = value as Partial<Lesson>;
  if (!l || l.format !== "living-physics-lesson" || l.version !== 1 || !Array.isArray(l.pages))
    throw Error("lesson.invalid");
  const text = (v: unknown, max = 20000) => (typeof v === "string" ? v.slice(0, max) : "");
  const domains = new Set(["circuit", "mechanics", "optics"]);
  return {
    format: "living-physics-lesson",
    version: 1,
    id: text(l.id, 64) || uid(),
    title: text(l.title, 200) || "Untitled lesson",
    author: text(l.author, 200),
    created: text(l.created, 40),
    updated: text(l.updated, 40),
    lang: l.lang === "bn" ? "bn" : "en",
    origin: text(l.origin, 300),
    pages: l.pages
      .filter((p) => p && domains.has((p as LessonPage).domain))
      .map((p) => ({
        id: text(p.id, 64) || uid(),
        domain: p.domain,
        title: text(p.title, 200),
        notes: text(p.notes),
        question:
          p.question && typeof p.question.prompt === "string"
            ? { prompt: text(p.question.prompt, 2000), answer: text(p.question.answer, 4000) }
            : null,
        snapshot: /^data:image\/(png|jpeg|webp);base64,/.test(p.snapshot || "") ? p.snapshot : "",
        readouts: Array.isArray(p.readouts) ? p.readouts.map((r) => text(r, 300)).slice(0, 40) : [],
        document: p.document ?? null,
        graph: p.graph && typeof p.graph === "object" ? { input: text(p.graph.input, 80), output: text(p.graph.output, 80) } : undefined,
      })),
  };
}

/** Embed lesson JSON in HTML safely: nothing in it can close the script element. */
export function lessonScript(lesson: Lesson) {
  // "<" and the JS line separators are escaped so nothing in the JSON can end the
  // script element or break older parsers.
  const json = JSON.stringify(lesson).replace(/[<\u2028\u2029]/g,
    (c) => "\\u" + c.charCodeAt(0).toString(16).padStart(4, "0"),
  );
  return `<script id="lesson-data" type="application/json">${json}</script>`;
}

export function fileName(title: string, ext: string) {
  const base = title
    .normalize("NFKC")
    .replace(/[\\/:*?"<>|\u0000-\u001f]+/g, " ")
    .trim()
    .replace(/\s+/g, "-")
    .slice(0, 80);
  return `${base || "lesson"}.${ext}`;
}
