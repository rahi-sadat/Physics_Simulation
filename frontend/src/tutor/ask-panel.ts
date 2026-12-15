// SPDX-License-Identifier: AGPL-3.0-only
// "Ask" panel shared by the labs: a student types a question and gets a short answer
// based on the scene on screen. Each lab supplies an AskSource (its facts); the panel
// shows only while /api/ask/status says a model can answer and a source is active.
import { language } from "../shell/language";
import { formatAnswer } from "./answer-format";
import css from "./ask-panel.css?inline";

export type AskDomain = "circuit" | "mechanics" | "optics";
export interface AskSource {
  domain: AskDomain;
  /** A scene is loaded and can be described. */
  ready(): boolean;
  facts(): { title: string; facts: string[] };
}

const COMMON = {
  en: {
    open: "Ask",
    send: "Send",
    close: "Close",
    more: "Explain more",
    waiting: "Thinking…",
    queued: "Waiting — {n} in line before you",
    note: "Answers use the numbers in this simulation. Check them against your book.",
    errors: {
      tutor_too_fast: "Too many questions at once. Wait a minute and try again.",
      tutor_daily_limit: "You've reached today's question limit.",
      tutor_busy: "The tutor is busy. Try again in a moment.",
      tutor_unavailable: "The tutor can't answer right now.",
      failed: "Couldn't reach the tutor.",
    } as Record<string, string>,
  },
  bn: {
    open: "প্রশ্ন",
    send: "পাঠাও",
    close: "বন্ধ",
    more: "আরও বুঝিয়ে বলো",
    waiting: "ভাবছি…",
    queued: "অপেক্ষা করো — তোমার আগে {n} জন",
    note: "উত্তর এই সিমুলেশনের মান ব্যবহার করে। বইয়ের সাথে মিলিয়ে নিও।",
    errors: {
      tutor_too_fast: "একসাথে অনেক প্রশ্ন। এক মিনিট পরে আবার চেষ্টা করো।",
      tutor_daily_limit: "আজকের প্রশ্নের সীমা শেষ।",
      tutor_busy: "এখন অনেক প্রশ্ন আসছে। একটু পরে চেষ্টা করো।",
      tutor_unavailable: "এই মুহূর্তে উত্তর দেওয়া যাচ্ছে না।",
      failed: "সংযোগ করা যায়নি।",
    } as Record<string, string>,
  },
};

const DOMAIN = {
  circuit: {
    en: {
      title: "Ask about this circuit",
      placeholder: "Type your question… e.g. why is the current smaller in R2?",
      empty: "Load or draw a circuit first, then ask about it.",
      chips: ["Explain this circuit", "How was the current found?", "What happens if I open the switch?"],
    },
    bn: {
      title: "এই বর্তনী নিয়ে প্রশ্ন করো",
      placeholder: "তোমার প্রশ্ন লেখো… যেমন: R2-এ তড়িৎপ্রবাহ কম কেন?",
      empty: "আগে একটি বর্তনী লোড করো বা আঁকো, তারপর প্রশ্ন করো।",
      chips: ["এই বর্তনীটি বুঝিয়ে দাও", "তড়িৎপ্রবাহ কীভাবে বের হলো?", "সুইচ খুললে কী হবে?"],
    },
  },
  mechanics: {
    en: {
      title: "Ask about this motion",
      placeholder: "Type your question… e.g. why does the block speed up?",
      empty: "Load a mechanics figure first, then ask about it.",
      chips: ["Explain this setup", "Which forces act here?", "How was the acceleration found?"],
    },
    bn: {
      title: "এই গতি নিয়ে প্রশ্ন করো",
      placeholder: "তোমার প্রশ্ন লেখো… যেমন: ব্লকটির বেগ বাড়ছে কেন?",
      empty: "আগে একটি বলবিদ্যার চিত্র লোড করো, তারপর প্রশ্ন করো।",
      chips: ["এই ব্যবস্থাটি বুঝিয়ে দাও", "এখানে কোন কোন বল কাজ করছে?", "ত্বরণ কীভাবে বের হলো?"],
    },
  },
  optics: {
    en: {
      title: "Ask about this optics figure",
      placeholder: "Type your question… e.g. why is the image inverted?",
      empty: "Load or upload an optics figure first, then ask about it.",
      chips: ["Explain what happens here", "How was the image distance found?", "Why is the image this size?"],
    },
    bn: {
      title: "এই আলোকবিজ্ঞানের চিত্র নিয়ে প্রশ্ন করো",
      placeholder: "তোমার প্রশ্ন লেখো… যেমন: প্রতিবিম্ব উল্টো কেন?",
      empty: "আগে একটি আলোকবিজ্ঞানের চিত্র লোড করো, তারপর প্রশ্ন করো।",
      chips: ["এখানে কী ঘটছে বুঝিয়ে দাও", "প্রতিবিম্বের দূরত্ব কীভাবে বের হলো?", "প্রতিবিম্ব এই আকারের কেন?"],
    },
  },
};

interface Turn {
  role: "user" | "assistant";
  text: string;
}

const lang = () => (language === "bn" ? "bn" : "en");

function el<K extends keyof HTMLElementTagNameMap>(tag: K, className = "", content = "") {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (content) node.textContent = content;
  return node;
}

/** Mounts the panel. `pick` returns the lab's source, or null while no lab can be asked. */
export function mountAskPanel(pick: () => AskSource | null) {
  // Embedded in the home page, the same frame moves from the printed figure (overlay)
  // to the slot and focus views; the CSS hides the panel only while it sits on the page.
  const style = el("style");
  style.textContent = css;
  document.head.append(style);

  const button = el("button", "ask-open");
  button.type = "button";
  const panel = el("section", "ask-panel");
  panel.hidden = true;
  panel.setAttribute("role", "dialog");
  const head = el("header", "ask-head");
  const heading = el("h2");
  const close = el("button", "ask-close", "×");
  close.type = "button";
  head.append(heading, close);
  const log = el("div", "ask-log");
  log.setAttribute("aria-live", "polite");
  const chips = el("div", "ask-chips");
  const form = el("form", "ask-form");
  const input = el("textarea");
  input.rows = 2;
  input.maxLength = 500;
  const send = el("button", "ask-send");
  send.type = "submit";
  form.append(input, send);
  const note = el("p", "ask-note");
  panel.append(head, log, chips, form, note);
  document.body.append(button, panel);

  const history: Turn[] = [];
  let busy = false;
  let domain: AskDomain = pick()?.domain ?? "circuit";

  function reset() {
    history.length = 0;
    log.replaceChildren();
    label();
  }

  function label() {
    const t = COMMON[lang()];
    const d = DOMAIN[domain][lang()];
    button.textContent = t.open;
    heading.textContent = d.title;
    close.setAttribute("aria-label", t.close);
    input.placeholder = d.placeholder;
    send.textContent = t.send;
    note.textContent = t.note;
    chips.replaceChildren(
      ...(history.length ? [t.more] : d.chips).map((chip) => {
        const b = el("button", "ask-chip", chip);
        b.type = "button";
        b.onclick = () => void ask(chip);
        return b;
      }),
    );
  }

  function bubble(role: Turn["role"] | "status", content: string) {
    const node = el("p", "ask-msg ask-" + role, content);
    log.append(node);
    log.scrollTop = log.scrollHeight;
    return node;
  }

  async function ask(question: string) {
    question = question.trim();
    if (!question || busy) return;
    const source = pick();
    if (!source || !source.ready()) {
      bubble("status", DOMAIN[domain][lang()].empty);
      return;
    }
    const t = COMMON[lang()];
    busy = true;
    send.disabled = true;
    input.value = "";
    bubble("user", question);
    const answer = bubble("assistant", t.waiting);
    answer.classList.add("ask-pending");
    let received = "";
    try {
      const { title, facts } = source.facts();
      const response = await fetch("/api/ask", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          question,
          language: lang(),
          domain: source.domain,
          title: title.slice(0, 200),
          facts: facts.map((fact) => fact.slice(0, 1000)),
          history: history.slice(-4),
        }),
      });
      if (!response.ok || !response.body) {
        const code = (await response.json().catch(() => null))?.detail?.code;
        throw new Error(code || "failed");
      }
      const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
      let buffer = "";
      for (;;) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += value;
        const lines = buffer.split("\n");
        buffer = lines.pop() ?? "";
        for (const line of lines) {
          if (!line.trim()) continue;
          const event = JSON.parse(line);
          if (event.type === "queued")
            answer.textContent =
              event.position > 1 ? t.queued.replace("{n}", String(event.position - 1)) : t.waiting;
          else if (event.type === "started") answer.textContent = t.waiting;
          else if (event.type === "text") {
            received += event.text;
            answer.innerHTML = formatAnswer(received);
            answer.classList.remove("ask-pending");
            log.scrollTop = log.scrollHeight;
          } else if (event.type === "error") throw new Error(event.code);
        }
      }
      if (!received) throw new Error("tutor_unavailable");
      history.push({ role: "user", text: question }, { role: "assistant", text: received.slice(0, 2000) });
    } catch (error) {
      const code = error instanceof Error ? error.message : "failed";
      answer.textContent = t.errors[code] ?? t.errors.failed;
      answer.className = "ask-msg ask-status";
    } finally {
      busy = false;
      send.disabled = false;
      label();
    }
  }

  button.onclick = () => {
    panel.hidden = !panel.hidden;
    if (!panel.hidden) input.focus();
  };
  close.onclick = () => (panel.hidden = true);
  form.onsubmit = (event) => {
    event.preventDefault();
    void ask(input.value);
  };
  input.onkeydown = (event) => {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      void ask(input.value);
    }
  };
  document.addEventListener("workspace:translate", label);
  label();
  button.hidden = true;

  // Show the button only while a model can answer and a lab is open; a different lab
  // starts a fresh conversation.
  let available = false;
  const refresh = () => {
    const source = pick();
    if (source && source.domain !== domain) {
      domain = source.domain;
      reset();
    }
    button.hidden = !(available && source);
    if (button.hidden) panel.hidden = true;
  };
  const poll = async () => {
    try {
      const status = await (await fetch("/api/ask/status")).json();
      available = Boolean(status.available);
    } catch {
      available = false;
    }
    refresh();
  };
  void poll();
  setInterval(() => void poll(), 30000);
  return { refresh, reset };
}
