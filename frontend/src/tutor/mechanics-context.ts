// SPDX-License-Identifier: AGPL-3.0-only
// Mechanics scene → short plain-text facts for the tutor, read from the workspace's own
// read-only inspector (window.mechanicsWorkspace): the scene as edited, the parameters,
// the solver's metrics and the state at the current playback time.
import type { Scene, State, Value } from "../domains/mechanics/types";

export interface MechanicsInspection {
  project: { current_scene: Scene; parameter_overrides: Record<string, number> } | null;
  time: number;
  supported?: boolean;
  selected?: string;
  metrics?: Record<string, number>;
  currentState?: State | null;
}

export function mechanicsInspection(): MechanicsInspection | undefined {
  try {
    return (window as unknown as { mechanicsWorkspace?: MechanicsInspection }).mechanicsWorkspace;
  } catch {
    return undefined;
  }
}

function num(value: number | null | undefined, unit = "") {
  if (value == null || !Number.isFinite(value)) return "unknown";
  return `${Number(value.toPrecision(4))} ${unit}`.trim();
}

function val(value: Value | null | undefined, unit?: string) {
  if (!value || value.number == null) return "unknown";
  const status = value.status === "given" ? "" : ` [${value.status}]`;
  return num(value.number, unit ?? value.unit) + status;
}

const words = (id: string) => id.replace(/_/g, " ");

export function mechanicsFacts(info: MechanicsInspection): { title: string; facts: string[] } {
  const scene = info.project?.current_scene;
  if (!scene) return { title: "", facts: ["No mechanics scene is loaded yet."] };
  const facts: string[] = [];
  facts.push(`Kind of problem: ${words(scene.archetype)}.`);
  if (scene.meta?.provenance === "partial")
    facts.push("The figure was only partly read; some values may be guesses the student should check.");
  if (scene.meta?.provenance === "demo_fallback" || scene.meta?.provenance === "authored")
    facts.push("This is a built-in or hand-built example, not read from the student's figure.");
  facts.push(`g = ${val(scene.constants?.g, "m/s²")}.`);
  for (const body of scene.bodies) {
    let line = `${body.id} (${words(body.type)}): mass ${val(body.mass, "kg")}`;
    if (body.on_surface) line += `, on ${body.on_surface}`;
    const v = body.initial?.velocity;
    if (v && (v.x.number || v.y.number)) line += `, initial velocity (${num(v.x.number)}, ${num(v.y.number)}) m/s`;
    facts.push(line + ".");
  }
  for (const s of scene.surfaces) {
    const parts = [`${s.id} (${words(s.type)})`];
    if (s.angle_deg?.number != null) parts.push(`angle ${val(s.angle_deg, "°")}`);
    if (s.length_m?.number != null) parts.push(`length ${val(s.length_m, "m")}`);
    if (s.mu_s?.number) parts.push(`static friction μs ${val(s.mu_s, "")}`);
    if (s.mu_k?.number) parts.push(`kinetic friction μk ${val(s.mu_k, "")}`);
    if (!s.mu_s?.number && !s.mu_k?.number) parts.push("frictionless");
    facts.push(parts.join(", ") + ".");
  }
  for (const l of scene.links) {
    const parts = [`${l.id} (${words(l.type)}) joins ${l.a.ref} and ${l.b.ref}`];
    if (l.length_m?.number != null) parts.push(`length ${val(l.length_m, "m")}`);
    if (l.k?.number != null) parts.push(`spring constant ${val(l.k, "N/m")}`);
    if (l.rest_length_m?.number != null) parts.push(`rest length ${val(l.rest_length_m, "m")}`);
    facts.push(parts.join(", ") + ".");
  }
  if (scene.pulleys.length) facts.push(`${scene.pulleys.length} pulley(s).`);
  for (const f of scene.forces)
    facts.push(`Applied force ${f.label || f.id} on ${f.body}: ${val(f.magnitude, "N")}.`);
  for (const [key, value] of Object.entries(scene.params ?? {}).slice(0, 12))
    facts.push(`Parameter ${words(key)} = ${val(value)}.`);
  for (const [key, value] of Object.entries(info.project?.parameter_overrides ?? {}).slice(0, 12))
    facts.push(`The student set ${words(key)} to ${num(value)}.`);
  for (const [key, value] of Object.entries(info.metrics ?? {}).slice(0, 16))
    facts.push(`Solved ${words(key)}: ${num(value)}.`);
  const state = info.currentState;
  if (state) {
    facts.push(`At t = ${num(state.t, "s")}: kinetic energy ${num(state.kinetic, "J")}, potential energy ${num(state.potential, "J")}.`);
    for (const [id, v] of Object.entries(state.velocities))
      facts.push(`At t = ${num(state.t, "s")}, ${id} velocity (${num(v.x)}, ${num(v.y)}) m/s.`);
    for (const [key, value] of Object.entries(state.scalars ?? {}).slice(0, 10))
      facts.push(`At t = ${num(state.t, "s")}, ${words(key)} = ${num(value)}.`);
  }
  if (info.supported === false) facts.push("The simulator cannot animate this scene yet.");
  const warnings = (scene.warnings ?? []).map((w) => w.code).filter(Boolean);
  if (warnings.length) facts.push(`Warnings: ${warnings.slice(0, 6).join(", ")}.`);
  if (info.selected) facts.push(`The student has selected ${info.selected}.`);
  return { title: words(scene.archetype), facts: facts.slice(0, 80) };
}
