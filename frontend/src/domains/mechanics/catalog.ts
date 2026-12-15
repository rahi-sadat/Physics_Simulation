// SPDX-License-Identifier: AGPL-3.0-only
import type { ArchetypeId, Scene } from "./types";
import { parseScene } from "./validate";

// Public examples use original source artwork and calibrated scenes. Internal
// synthetic regression fixtures never populate the student-facing menu.
const documents = import.meta.glob("../../../../fixtures/mechanics/textbook/*.scene.json", {
  eager: true,
  import: "default",
});
const images = import.meta.glob("../../../../fixtures/mechanics/textbook/*.png", {
  eager: true,
  query: "?url",
  import: "default",
});
export const exampleNames: ArchetypeId[] = ["projectile", "incline_block", "pendulum"];

export function example(name: string): { scene: Scene; url: string } {
  const path = `../../../../fixtures/mechanics/textbook/${name}`;
  if (!documents[`${path}.scene.json`] || !images[`${path}.png`])
    throw new Error(`Unknown textbook example: ${name}`);
  return {
    scene: parseScene(documents[`${path}.scene.json`]),
    url: images[`${path}.png`] as string,
  };
}
