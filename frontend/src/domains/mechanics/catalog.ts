import type { Scene } from "./types";
import { parseScene } from "./validate";

const documents = import.meta.glob("../../../../fixtures/mechanics/*.json", {
  eager: true,
  import: "default",
});
const images = import.meta.glob("../../../../fixtures/mechanics/*.png", {
  eager: true,
  query: "?url",
  import: "default",
});
export const fixtureNames = Object.keys(documents).map((p) =>
  p.split("/").at(-1)!.replace(".json", ""),
);
export function fixture(name: string): { scene: Scene; url: string } {
  const path = `../../../../fixtures/mechanics/${name}`;
  return {
    scene: parseScene(documents[`${path}.json`]),
    url: images[`${path}.png`] as string,
  };
}

/** The examples a student can pick: the kinds the detector also finds on a real page.
 * Springs and the test variants (mirrored, ruled, grid) stay test fixtures only. */
export const exampleNames = fixtureNames.filter(
  (n) => !/^spring|_(mirrored|ruled|grid)$/.test(n),
);

/** Example images carry a "SYNTHETIC / AUTHORED: …" caption for the tests in their top
 * strip; the lab shows the figure without it. */
export async function withoutFixtureCaption(blob: Blob): Promise<Blob> {
  try {
    const bitmap = await createImageBitmap(blob);
    const canvas = document.createElement("canvas");
    canvas.width = bitmap.width;
    canvas.height = bitmap.height;
    const ctx = canvas.getContext("2d")!;
    ctx.drawImage(bitmap, 0, 0);
    const [r, g, b] = ctx.getImageData(4, bitmap.height - 4, 1, 1).data;
    ctx.fillStyle = `rgb(${r} ${g} ${b})`;
    ctx.fillRect(0, 0, Math.min(bitmap.width * 0.55, 460), Math.min(48, bitmap.height * 0.09));
    return await new Promise<Blob>((ok) => canvas.toBlob((v) => ok(v || blob), "image/png"));
  } catch {
    return blob;
  }
}
