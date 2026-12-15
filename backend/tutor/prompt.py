# SPDX-License-Identifier: AGPL-3.0-only
"""Turns a lab's scene facts and the student's question into chat messages."""

LANGUAGES = {"en": "English", "bn": "Bangla (বাংলা), using Bangla script"}

DOMAIN_NAMES = {
    "circuit": "an electric circuit simulation",
    "mechanics": "a mechanics simulation",
    "optics": "an optics (lenses and mirrors) simulation",
}

SYSTEM = """You are a patient physics tutor inside {domain} used by school students.
The student is looking at a scene the app built from a figure they uploaded or drew by hand.
The app's solver has already computed exact results; they are listed under SIMULATION.

Rules:
- Use only the numbers in SIMULATION. Never invent a value. If something needed is missing,
  say what is missing.
- If a value looks wrong (for example misread from the figure), say which value to check
  and how to fix it in the lab.
- Begin with the key idea or a hint, in 2 to 4 short sentences (about 100 words), unless
  the student asks you to explain more. Show at most one or two formula lines with the
  numbers put in.
- Plain text only. The answer is shown as plain text, so never use LaTeX: no backslashes,
  no \\frac, no \\text, no $ or \\( \\) or \\[ \\]. Write a formula the way you would type it:
  I = V / R = 12 V / 2 Ω = 6 A. No markdown tables. Always give units, for example 2.5 A.
- Answer in {language}.
- If the question is not about physics or this scene, answer briefly and kindly steer back.

SIMULATION
{facts}"""


def build_messages(domain, language, title, facts, history, question):
    lines = []
    if title:
        lines.append(f"Title: {title}")
    lines.extend(f"- {fact}" for fact in facts)
    system = SYSTEM.format(
        domain=DOMAIN_NAMES.get(domain, "a physics simulation"),
        language=LANGUAGES.get(language, "English"),
        facts="\n".join(lines) or "- (no scene loaded yet)",
    )
    messages = [{"role": "system", "content": system}]
    for turn in history:
        messages.append({"role": turn.role, "content": turn.text})
    messages.append({"role": "user", "content": question})
    return messages
