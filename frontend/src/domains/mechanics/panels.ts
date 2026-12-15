// SPDX-License-Identifier: AGPL-3.0-only
import { t } from "../../shell";
import type { Scene } from "./types";
import { el, button, select } from "./workspace-dom";
import { nameOf, objects } from "./authoring";
import { valueAt } from "./validate";
import { componentName } from "./upload-panel";
import type { MechanicsUploadPanel } from "./upload-panel";
import { placeWorkedMath } from "../../shared/worked-math";

export type WorkspaceMode = "explore" | "fix" | "advanced";
export const INSPECT_KEY = "mechanics-inspect";

/** Arrange the existing controls into a simulation-first screen.
 *
 * Visible by default: the source bar, a short status, the moving diagram, the
 * playback bar and the physical parameters. Everything else (modes, evidence,
 * provenance, overlays, export, authoring) lives in one collapsed Inspect drawer,
 * which opens by itself when Fix or Advanced mode needs its tools. */
export class WorkspacePanels {
  readonly inspector: HTMLElement;
  readonly component: HTMLSelectElement;
  readonly uploadBody: HTMLElement;
  readonly center: HTMLElement;
  readonly alternatives: HTMLElement;
  readonly inspect: HTMLDetailsElement;
  readonly fix: HTMLButtonElement;
  private nav: HTMLElement;
  private advanced: HTMLElement[];
  private repairs: HTMLElement[];
  private labels: HTMLElement;
  private evidence: HTMLDetailsElement;
  private sourcebar: HTMLElement;
  constructor(
    readonly root: HTMLElement,
    changeMode: (mode: WorkspaceMode) => void,
    selectObject: (id: string) => void,
  ) {
    const q = <T extends HTMLElement>(selector: string) =>
      root.querySelector<T>(selector)!;
    const parentOf = (selector: string) => q(selector).parentElement!;
    const top = q(".mech-toolbar");
    const layout = q(".mech-layout");
    const diagram = layout.firstElementChild as HTMLElement,
      aside = layout.lastElementChild as HTMLElement;
    const viewport = q(".mech-viewport");
    const overlays = diagram.querySelector<HTMLElement>(".mech-toolbar")!;

    const shell = el("div");
    shell.className = "mech-shell";
    root.append(shell);
    const main = el("div", shell);
    main.className = "mech-main";
    const side = el("aside", shell);
    side.className = "mech-side";

    // Source: compact drop target and sample picker. The upload panel adds its
    // drop button here; its receipts and previews go to the Inspect drawer.
    this.sourcebar = el("div", main);
    this.sourcebar.className = "mech-sourcebar";
    this.sourcebar.append(parentOf('[data-testid="mechanics-fixture"]'));
    this.uploadBody = el("div");
    this.center = el("div", main);
    this.center.className = "mech-status";
    const analysis = q(".mech-analysis");
    const options = analysis.querySelector<HTMLElement>(".mech-toolbar")!;
    this.center.append(analysis);
    const readiness = el("div", this.center);
    readiness.className = "mech-readiness";
    readiness.append(q('[data-testid="mechanics-readiness"]'));
    this.fix = button(readiness, "fix_interpretation", () => changeMode("fix"));
    this.fix.className = "mech-fix";
    this.alternatives = el("div", this.center);
    this.alternatives.className = "mech-alternatives";
    this.alternatives.dataset.testid = "mechanics-alternatives";
    this.alternatives.hidden = true;
    for (const id of ["mechanics-notice", "mechanics-handwriting-notice"])
      this.center.append(q(`[data-testid="${id}"]`));

    main.append(viewport);
    const controls = parentOf('[data-action="play"]');
    controls.className = "mech-toolbar mech-playback";
    main.append(controls);
    const time = parentOf('[data-testid="mechanics-time"]');
    time.classList.add("mech-timeline");
    main.append(time);
    const graphs = root.querySelector<HTMLElement>("#mech-panel-graphs");
    // In the explorer's slot the graphs move beside the figure, like the worked formula.
    if (graphs) placeWorkedMath(graphs, main, side);
    placeWorkedMath(q('[data-testid="mechanics-worked"]'), main, side);

    // Physical parameters: the one panel that stays open next to the diagram.
    const parameters = aside.querySelector<HTMLElement>(".mech-params")!;
    side.append(parameters);
    const original = q('[data-action="back_original"]');
    original.classList.add("mech-secondary-action");
    parameters.querySelector("h2")!.after(original);

    // Inspect drawer.
    this.inspect = el("details", side);
    this.inspect.className = "mech-inspect";
    this.inspect.dataset.testid = "mechanics-inspect";
    const summary = el("summary", this.inspect, "inspect");
    // Remember only the viewer's own choice; automatic opening is not saved.
    try {
      this.inspect.open = localStorage.getItem(INSPECT_KEY) === "open";
    } catch {
      /* Storage may be unavailable; the drawer simply starts collapsed. */
    }
    summary.addEventListener("click", () => {
      const next = !this.inspect.open;
      try {
        localStorage.setItem(INSPECT_KEY, next ? "open" : "closed");
      } catch {
        /* Not persisted. */
      }
    });
    const body = el("div", this.inspect);
    body.className = "mech-inspect-body";
    this.nav = el("nav", body);
    this.nav.className = "mech-modebar";
    this.nav.setAttribute("aria-label", t("mech.workspace_mode"));
    button(this.nav, "explore", () => changeMode("explore"));
    this.nav.append(q('[data-action="edit_scene"]'));
    for (const id of ["mechanics-provenance", "mechanics-validation"])
      body.append(q(`[data-testid="${id}"]`));
    const view = el("section", body);
    el("h3", view, "diagram");
    view.append(overlays);
    this.inspector = el("section", body);
    this.inspector.className = "mech-context";
    el("h3", this.inspector, "component_inspector");
    this.component = select(
      this.inspector,
      "selected_component",
      [],
      selectObject,
    );
    this.component.dataset.testid = "mechanics-selection";
    this.labels = el("details", this.inspector);
    el("summary", this.labels, "linked_labels");
    body.append(aside); // remaining tabs: warnings, readouts, graphs
    aside.className = "mech-tabpanel";
    this.evidence = el("details", body);
    this.evidence.className = "mech-evidence";
    el("summary", this.evidence, "analysis_evidence");
    this.evidence.append(this.uploadBody);
    const settings = el("details", body);
    settings.className = "mech-setup";
    el("summary", settings, "analysis_settings");
    settings.append(
      options,
      parentOf('[data-testid="mechanics-import"]'),
      parentOf('[data-action="save_correction"]'),
      q('[data-i18n="mech.author_hint"]'),
      q('[data-i18n="mech.review"]'),
    );
    top.classList.add("mech-filebar");
    body.append(top);
    const setup = el("section", body);
    setup.className = "mech-authoring-setup";
    setup.append(
      parentOf('[data-field="archetype"]'),
      q('[data-action="place_template"]'),
      q('[data-action="run"]'),
    );
    body.append(q(".mech-editor"));
    this.advanced = [q('[data-action="place_template"]')];
    this.repairs = [setup];
    layout.remove();
  }
  /** Move the upload panel's pieces: drop target and live status stay visible. */
  place(upload: MechanicsUploadPanel) {
    const card = upload.preview.frame.parentElement!;
    this.sourcebar.prepend(
      card.querySelector<HTMLElement>('[data-testid="mechanics-dropzone"]')!,
    );
    // The upload card adopted the live analysis status; bring it back into view.
    const analysis = card.querySelector<HTMLElement>(".mech-analysis")!;
    this.center.prepend(
      upload.banner,
      upload.recognizer,
      upload.assumptions,
      analysis,
    );
    for (const id of ["mechanics-pendulum-candidates", "mechanics-retry"])
      this.center.append(
        card.querySelector<HTMLElement>(`[data-testid="${id}"]`)!,
      );
    // The source preview, stepper and OCR evidence open inside the drawer.
    this.evidence.open = true;
  }
  open() {
    this.inspect.open = true;
  }
  refresh(
    mode: WorkspaceMode,
    scene: Scene | undefined,
    selected: string,
    needsReview: boolean,
  ) {
    this.root.dataset.mode = mode;
    for (const [action, value] of [
      ["explore", "explore"],
      ["edit_scene", "advanced"],
    ]) {
      const b = this.nav.querySelector<HTMLButtonElement>(
        `[data-action="${action}"]`,
      )!;
      b.setAttribute("aria-pressed", String(value === mode));
    }
    this.fix.setAttribute("aria-pressed", String(mode === "fix"));
    // Fix interpretation is one contextual action, offered only when needed.
    this.fix.hidden = !scene || (mode === "explore" && !needsReview);
    this.nav.setAttribute("aria-label", t("mech.workspace_mode"));
    for (const n of this.advanced) n.hidden = mode !== "advanced";
    for (const n of this.repairs) n.hidden = mode === "explore";
    const selectedBefore = this.component.value;
    this.component.replaceChildren();
    if (scene)
      for (const object of objects(scene).filter(
        (v) =>
          mode !== "explore" ||
          scene.bodies.includes(v as any) ||
          scene.surfaces.includes(v as any) ||
          scene.links.includes(v as any) ||
          scene.pulleys.includes(v as any),
      )) {
        const o = el("option", this.component);
        o.value = object.id;
        o.textContent =
          mode === "advanced"
            ? nameOf(scene, object.id)
            : componentName(scene, object.id);
      }
    this.component.value = selected || selectedBefore;
    this.component.disabled = !scene;
    for (const node of [...this.labels.children].slice(1)) node.remove();
    if (scene) {
      const owners = new Set([selected]);
      for (const link of scene.links)
        if ([link.a.ref, link.b.ref].includes(selected)) owners.add(link.id);
      const related = new Set(
        scene.bindings
          .filter(
            (b) =>
              owners.has(b.path.split(".")[1]) || b.path.startsWith("params."),
          )
          .map((b) => b.path),
      );
      for (const label of scene.annotations.filter(
        (a) => a.bound_to && related.has(a.bound_to),
      )) {
        const value = valueAt(scene, label.bound_to!);
        const p = el("p", this.labels);
        p.textContent = `${label.geometry.text ?? ""} → ${value.number ?? "?"} ${value.unit} · ${t(`mech.${value.status}`)}`;
      }
      this.labels.hidden = this.labels.children.length === 1;
    } else this.labels.hidden = true;
  }
}
