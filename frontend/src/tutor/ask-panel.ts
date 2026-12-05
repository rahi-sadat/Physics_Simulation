// "Ask" panel for the lab: a student types a question and gets a short answer based on
// the circuit on screen (read from their figure or edited by hand). Loaded by lab.html
// as its own entry; it shows only when /api/ask/status says a model can answer.
import { language } from "../shell/language";
import { circuitSnapshot } from "./lab-bridge";
import { circuitFacts } from "./circuit-context";
import { formatAnswer } from "./answer-format";
import "./ask-panel.css";

const TEXT = {
  en: {
    open: "Ask",
    title: "Ask about this circuit",
    placeholder: "Type your question… e.g. why is the current smaller in R2?",
    send: "Send",
    close: "Close",
    more: "Explain more",
    waiting: "Thinking…",
    queued: "Waiting — {n} in line before you",
    note: "Answers use the numbers in this simulation. Check them against your book.",
    empty: "Load or draw a circuit first, then ask about it.",
    chips: ["Explain this circuit", "How was the current found?", "What happens if I open the switch?"],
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
    title: "এই বর্তনী নিয়ে প্রশ্ন করো",
    placeholder: "তোমার প্রশ্ন লেখো… যেমন: R2-এ তড়িৎপ্রবাহ কম কেন?",
    send: "পাঠাও",
    close: "বন্ধ",
    more: "আরও বুঝিয়ে বলো",
    waiting: "ভাবছি…",
    queued: "অপেক্ষা করো — তোমার আগে {n} জন",
    note: "উত্তর এই সিমুলেশনের মান ব্যবহার করে। বইয়ের সাথে মিলিয়ে নিও।",
    empty: "আগে একটি বর্তনী লোড করো বা আঁকো, তারপর প্রশ্ন করো।",
    chips: ["এই বর্তনীটি বুঝিয়ে দাও", "তড়িৎপ্রবাহ কীভাবে বের হলো?", "সুইচ খুললে কী হবে?"],
    errors: {
      tutor_too_fast: "একসাথে অনেক প্রশ্ন। এক মিনিট পরে আবার চেষ্টা করো।",
      tutor_daily_limit: "আজকের প্রশ্নের সীমা শেষ।",
      tutor_busy: "এখন অনেক প্রশ্ন আসছে। একটু পরে চেষ্টা করো।",
      tutor_unavailable: "এই মুহূর্তে উত্তর দেওয়া যাচ্ছে না।",
      failed: "সংযোগ করা যায়নি।",
    } as Record<string, string>,
  },
};

interface Turn {
  role: "user" | "assistant";
  text: string;
}

const text = () => TEXT[language === "bn" ? "bn" : "en"];

function el<K extends keyof HTMLElementTagNameMap>(tag: K, className = "", content = "") {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (content) node.textContent = content;
  return node;
}

function mount() {
  const embed = new URLSearchParams(location.search).get("embed");
  if (embed === "overlay") return;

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

  function label() {
    const t = text();
    button.textContent = t.open;
    heading.textContent = t.title;
    close.setAttribute("aria-label", t.close);
    input.placeholder = t.placeholder;
    send.textContent = t.send;
    note.textContent = t.note;
    chips.replaceChildren(
      ...(history.length ? [t.more] : t.chips).map((chip) => {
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
    const snap = circuitSnapshot();
    if (!snap?.active || !snap.net) {
      bubble("status", text().empty);
      return;
    }
    busy = true;
    send.disabled = true;
    input.value = "";
    bubble("user", question);
    const answer = bubble("assistant", text().waiting);
    answer.classList.add("ask-pending");
    const { title, facts } = circuitFacts(snap);
    let received = "";
    try {
      const response = await fetch("/api/ask", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          question,
          language: language === "bn" ? "bn" : "en",
          domain: "circuit",
          title,
          facts,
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
              event.position > 1 ? text().queued.replace("{n}", String(event.position - 1)) : text().waiting;
          else if (event.type === "started") answer.textContent = text().waiting;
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
      answer.textContent = text().errors[code] ?? text().errors.failed;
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
  // New circuit: start a fresh conversation.
  for (const name of ["workspace:imported", "workspace:example", "workspace:loaded"])
    document.addEventListener(name, () => {
      history.length = 0;
      log.replaceChildren();
      label();
    });
  document.addEventListener("workspace:translate", label);
  label();
  button.hidden = true;

  // Show the button only while a model can answer and the circuit lab is open.
  let available = false;
  const refresh = () => {
    const circuit = circuitSnapshot()?.active !== false;
    button.hidden = !(available && circuit);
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
  document.addEventListener("change", (event) => {
    if ((event.target as HTMLElement)?.id === "domain") setTimeout(refresh, 0);
  });
}

if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", mount);
else mount();
