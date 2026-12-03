// Lesson drawer in the page explorer: every live figure can become a lesson page with
// the author's notes and an optional predict-first question. Lessons save in this
// browser, present full screen, download as one offline HTML file or print to PDF.
import { icon } from "./icons";
import { toast } from "./toast";
import {
  newLesson,
  parseLesson,
  lessonScript,
  fileName,
  uid,
  type Lesson,
  type LessonPage,
  type LessonDomain,
} from "../lesson/model";
import { lessonStore } from "../lesson/store";

export interface Capture {
  domain: LessonDomain;
  title: string;
  snapshot: string;
  readouts: string[];
  document: unknown;
}

/** A figure on the open page that could become a lesson page. */
export interface LessonOffer {
  label: string;
  live: boolean;
  /** being read or waiting its turn */
  busy: boolean;
  add: () => Promise<void>;
}

export interface LessonSource {
  offers(): LessonOffer[];
  bringToLife(): void;
}

const h = <K extends keyof HTMLElementTagNameMap>(
  tag: K,
  cls = "",
  html = "",
) => {
  const el = document.createElement(tag);
  if (cls) el.className = cls;
  if (html) el.innerHTML = html;
  return el;
};

function download(name: string, blob: Blob) {
  const a = h("a");
  a.href = URL.createObjectURL(blob);
  a.download = name;
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 4000);
}

/** The offline player with this lesson inside it: one file, no server, no internet. */
export async function lessonHtml(lesson: Lesson) {
  const response = await fetch("/lesson-player.html", { cache: "no-store" });
  if (!response.ok) throw Error("player_missing");
  const player = await response.text();
  const at = player.lastIndexOf("</body>");
  if (at < 0) throw Error("player_invalid");
  return player.slice(0, at) + lessonScript(lesson) + player.slice(at);
}

export class LessonPanel {
  root = h("aside", "lesson-drawer");
  button = h("button", "btn lesson-toggle");
  private lesson: Lesson = newLesson();
  private list = h("ol", "lesson-pages");
  private offerBox = h("section", "lesson-offers");
  /** Set by the page explorer: the figures on the page it shows. */
  source: LessonSource | null = null;
  private titleInput = h("input", "lesson-title");
  private picker = h("select", "lesson-picker");
  private saveTimer = 0;

  constructor() {
    this.root.hidden = true;
    this.root.setAttribute("aria-label", "Lesson builder");
    this.button.innerHTML = `${icon.file}<span class="nav-label">Lesson</span><b class="lesson-count">0</b>`;
    this.button.title = "Open the lesson you are building";
    this.button.onclick = () => this.toggle();
    this.build();
    void this.restore();
  }

  private build() {
    const head = h("header", "lesson-head");
    const close = h("button", "btn ghost icon", icon.close);
    close.setAttribute("aria-label", "Close the lesson builder");
    close.onclick = () => this.toggle(false);
    this.titleInput.setAttribute("aria-label", "Lesson title");
    this.titleInput.placeholder = "Lesson title";
    this.titleInput.oninput = () => {
      this.lesson.title = this.titleInput.value;
      this.changed(false);
    };
    head.append(h("div", "eyebrow", "Lesson"), close, this.titleInput);

    const actions = h("div", "lesson-actions");
    const act = (
      label: string,
      ic: string,
      run: () => void,
      primary = false,
    ) => {
      const b = h(
        "button",
        `btn${primary ? " primary" : ""}`,
        `${ic}<span>${label}</span>`,
      );
      b.onclick = run;
      actions.append(b);
      return b;
    };
    act("Present", icon.play, () => void this.present(false), true);
    act("Download", icon.upload, () => void this.downloadHtml());
    act("Print / PDF", icon.file, () => void this.present(true));
    const more = h("div", "lesson-more");
    const file = h("input") as HTMLInputElement;
    file.type = "file";
    file.accept = ".json,.html,application/json,text/html";
    file.hidden = true;
    file.onchange = () => {
      const f = file.files?.[0];
      file.value = "";
      if (f) void this.importFile(f);
    };
    const moreBtn = (label: string, run: () => void) => {
      const b = h("button", "btn ghost small", label);
      b.onclick = run;
      more.append(b);
    };
    this.picker.setAttribute("aria-label", "Saved lessons");
    this.picker.onchange = () => void this.openSaved(this.picker.value);
    more.append(this.picker);
    moreBtn("New", () => void this.startNew());
    moreBtn("Open file", () => file.click());
    moreBtn("Save file", () =>
      download(
        fileName(this.lesson.title, "lesson.json"),
        new Blob([JSON.stringify(this.lesson)], { type: "application/json" }),
      ),
    );
    moreBtn("Delete", () => void this.deleteLesson());
    more.append(file);

    const empty = h(
      "p",
      "lesson-empty",
      "Every live figure can become a lesson page, frozen exactly as it is now. Add it, then write what students should notice and ask them to predict before they see it move.",
    );
    this.root.append(head, actions, more, empty, this.offerBox, this.list);
  }

  private async restore() {
    try {
      const saved = await lessonStore.list();
      if (saved[0]) this.lesson = parseLesson(saved[0]);
      await this.refreshPicker();
    } catch {
      /* Private windows may refuse storage: lessons then live until the tab closes. */
    }
    this.render();
  }

  private async refreshPicker() {
    let saved: Lesson[] = [];
    try {
      saved = await lessonStore.list();
    } catch {
      saved = [];
    }
    if (!saved.some((l) => l.id === this.lesson.id)) saved.unshift(this.lesson);
    this.picker.replaceChildren(
      ...saved.map((l) => {
        const o = new Option(
          `${l.title || "Untitled"} · ${l.pages.length} p`,
          l.id,
        );
        o.selected = l.id === this.lesson.id;
        return o;
      }),
    );
  }

  toggle(open = this.root.hidden) {
    this.root.hidden = !open;
    this.button.setAttribute("aria-pressed", String(open));
    this.button.classList.toggle("primary", open);
    if (open) {
      this.refreshOffers();
      if (this.lesson.pages.length) this.titleInput.focus();
    }
  }

  /** The figures of the open page, each one click away from becoming a lesson page. */
  refreshOffers() {
    if (this.root.hidden) return;
    const offers = this.source?.offers() ?? [];
    this.offerBox.replaceChildren();
    if (!offers.length) return;
    const taken = new Set(this.lesson.pages.map((p) => p.title));
    const live = offers.filter((o) => o.live);
    const head = h(
      "div",
      "lesson-offers-head",
      `<span class="eyebrow">Figures on this page</span>`,
    );
    this.offerBox.append(head);
    if (live.length > 1) {
      const all = h(
        "button",
        "btn ghost small",
        `${icon.plus}<span>Add all ${live.length}</span>`,
      );
      all.onclick = async () => {
        all.disabled = true;
        for (const o of live) await o.add();
        all.disabled = false;
      };
      head.append(all);
    }
    const row = h("div", "lesson-offer-list");
    for (const o of offers) {
      const added = taken.has(o.label);
      const b = h(
        "button",
        `btn lesson-offer${o.live && !added ? " primary" : ""}`,
        `${added ? icon.check : icon.plus}<span>${o.label}</span>${o.live ? "" : `<small>${o.busy ? "coming to life…" : "not live yet"}</small>`}`,
      ) as HTMLButtonElement;
      b.disabled = !o.live;
      b.title = !o.live
        ? "Bring this figure to life first"
        : added
          ? "Already in the lesson; add its present state as another page"
          : "Add this figure, as it is now, as a lesson page";
      b.onclick = async () => {
        b.disabled = true;
        await o.add();
        b.disabled = false;
      };
      row.append(b);
    }
    this.offerBox.append(row);
    if (!live.length && !offers.some((o) => o.busy)) {
      const life = h(
        "button",
        "btn primary",
        `${icon.play}<span>Bring all to life</span>`,
      );
      life.onclick = () => this.source?.bringToLife();
      this.offerBox.append(
        h(
          "p",
          "lesson-offer-hint",
          "Figures join a lesson once they are live.",
        ),
        life,
      );
    }
  }

  add(capture: Capture, title: string) {
    const page: LessonPage = {
      id: uid(),
      domain: capture.domain,
      title,
      notes: "",
      question: null,
      snapshot: capture.snapshot,
      readouts: capture.readouts || [],
      document: capture.document,
    };
    this.lesson.pages.push(page);
    if (
      this.lesson.title === "Untitled lesson" &&
      this.lesson.pages.length === 1
    )
      this.lesson.title = capture.title && capture.title.length <= 60 ? capture.title : title;
    this.changed();
    this.toggle(true);
    requestAnimationFrame(() =>
      this.list.lastElementChild
        ?.querySelector<HTMLTextAreaElement>("textarea")
        ?.focus(),
    );
    toast(`Added page ${this.lesson.pages.length} to “${this.lesson.title}”.`);
  }

  private changed(rerender = true) {
    if (rerender) this.render();
    this.button.querySelector(".lesson-count")!.textContent = String(
      this.lesson.pages.length,
    );
    clearTimeout(this.saveTimer);
    this.saveTimer = window.setTimeout(() => void this.save(), 400);
  }

  private async save() {
    try {
      await lessonStore.put(this.lesson);
      await this.refreshPicker();
    } catch {
      /* not persistent in this window */
    }
  }

  private render() {
    this.titleInput.value = this.lesson.title;
    this.button.querySelector(".lesson-count")!.textContent = String(
      this.lesson.pages.length,
    );
    this.root.classList.toggle("has-pages", this.lesson.pages.length > 0);
    this.list.replaceChildren(
      ...this.lesson.pages.map((p, i) => this.card(p, i)),
    );
    this.refreshOffers();
  }

  private card(page: LessonPage, index: number) {
    const li = h("li", "lesson-card");
    li.style.setProperty("--d", `var(--${page.domain})`);
    const top = h("div", "lesson-card-top");
    const thumb = h("img", "lesson-thumb") as HTMLImageElement;
    thumb.alt = "";
    if (page.snapshot) thumb.src = page.snapshot;
    const title = h("input", "lesson-page-title") as HTMLInputElement;
    title.value = page.title;
    title.setAttribute("aria-label", `Page ${index + 1} title`);
    title.oninput = () => {
      page.title = title.value;
      this.changed(false);
    };
    const tools = h("div", "lesson-card-tools");
    const tool = (
      ic: string,
      label: string,
      run: () => void,
      disabled = false,
    ) => {
      const b = h("button", "btn ghost icon", ic);
      b.setAttribute("aria-label", label);
      b.title = label;
      b.disabled = disabled;
      b.onclick = run;
      tools.append(b);
    };
    const move = (d: number) => {
      const pages = this.lesson.pages;
      [pages[index], pages[index + d]] = [pages[index + d], pages[index]];
      this.changed();
    };
    tool("↑", "Move page up", () => move(-1), index === 0);
    tool(
      "↓",
      "Move page down",
      () => move(1),
      index === this.lesson.pages.length - 1,
    );
    tool(icon.close, "Remove page", () => {
      this.lesson.pages.splice(index, 1);
      this.changed();
    });
    top.append(h("span", "lesson-num", String(index + 1)), thumb, title, tools);

    const notes = h("textarea", "lesson-notes") as HTMLTextAreaElement;
    notes.rows = 3;
    notes.placeholder =
      "What should students notice? (**bold** and line breaks work)";
    notes.value = page.notes;
    notes.oninput = () => {
      page.notes = notes.value;
      this.changed(false);
    };

    const ask = h("label", "lesson-ask");
    const askBox = h("input") as HTMLInputElement;
    askBox.type = "checkbox";
    askBox.checked = !!page.question;
    ask.append(
      askBox,
      document.createTextNode(" Ask for a prediction before it runs"),
    );
    const q = h("div", "lesson-question");
    q.hidden = !page.question;
    const prompt = h("input") as HTMLInputElement;
    prompt.placeholder = "e.g. What happens to the current if R₂ doubles?";
    prompt.value = page.question?.prompt || "";
    const answer = h("textarea") as HTMLTextAreaElement;
    answer.rows = 2;
    answer.placeholder = "Explanation shown after they predict (optional)";
    answer.value = page.question?.answer || "";
    const sync = () => {
      page.question = askBox.checked
        ? { prompt: prompt.value, answer: answer.value }
        : null;
      q.hidden = !askBox.checked;
      this.changed(false);
    };
    askBox.onchange = () => {
      if (askBox.checked && !prompt.value)
        prompt.value = defaultPrompt(page.domain);
      sync();
      if (askBox.checked) prompt.focus();
    };
    prompt.oninput = answer.oninput = sync;
    q.append(prompt, answer);
    li.append(top, notes, ask, q);
    return li;
  }

  private async present(print: boolean) {
    if (!this.lesson.pages.length)
      return toast("Add a figure to the lesson first.", true);
    await this.save();
    window.open(
      `/lesson.html?id=${encodeURIComponent(this.lesson.id)}${print ? "&print=1" : ""}`,
      "_blank",
    );
  }

  private async downloadHtml() {
    if (!this.lesson.pages.length)
      return toast("Add a figure to the lesson first.", true);
    try {
      const html = await lessonHtml(this.lesson);
      download(
        fileName(this.lesson.title, "html"),
        new Blob([html], { type: "text/html" }),
      );
      toast(
        "Downloaded. The file opens in any browser, offline, with the circuits and optics still live.",
      );
    } catch {
      toast(
        "The lesson player is not built yet. Run the frontend build, then try again.",
        true,
      );
    }
  }

  private async importFile(file: File) {
    try {
      const text = await file.text();
      let data: unknown;
      if (/^\s*</.test(text)) {
        const m = text.match(
          /<script id="lesson-data" type="application\/json">([\s\S]*?)<\/script>/,
        );
        if (!m) throw Error("no lesson");
        data = JSON.parse(m[1]);
      } else data = JSON.parse(text);
      const lesson = parseLesson(data);
      lesson.id = uid(); // an imported copy never overwrites a lesson already here
      this.lesson = lesson;
      this.changed();
      toast(`Opened “${lesson.title}” (${lesson.pages.length} pages).`);
    } catch {
      toast("That file is not a Living Physics lesson.", true);
    }
  }

  private async openSaved(id: string) {
    const saved = await lessonStore.get(id).catch(() => undefined);
    if (saved) {
      this.lesson = parseLesson(saved);
      this.render();
    }
  }

  private async startNew() {
    await this.save();
    this.lesson = newLesson();
    this.changed();
    this.titleInput.select();
  }

  private async deleteLesson() {
    if (
      !confirm(
        `Delete “${this.lesson.title}” from this browser? This cannot be undone.`,
      )
    )
      return;
    await lessonStore.remove(this.lesson.id).catch(() => undefined);
    const rest = await lessonStore.list().catch(() => [] as Lesson[]);
    this.lesson = rest[0] ? parseLesson(rest[0]) : newLesson();
    await this.refreshPicker();
    this.render();
  }
}

function defaultPrompt(domain: LessonDomain) {
  return domain === "circuit"
    ? "Before you change anything: which part carries the most current, and why?"
    : domain === "optics"
      ? "Where will the image form if the object moves closer to the lens? Real or virtual?"
      : "Predict: how will the motion change if the mass doubles?";
}
