// SPDX-License-Identifier: AGPL-3.0-only
import { test } from "node:test";
import assert from "node:assert/strict";
import { findFigures } from "../src/hub/api";

test("an old running backend cannot display its stale figure boxes", async () => {
  const original = globalThis.fetch;
  const calls: string[] = [];
  globalThis.fetch = async (url) => {
    calls.push(String(url));
    return new Response("not found", { status: 404 });
  };
  try {
    await assert.rejects(findFigures("document", 0), /Restart the app/);
    assert.deepEqual(calls, ["/api/page-detector"]);
  } finally {
    globalThis.fetch = original;
  }
});

test("the current backend returns its figure boxes after version verification", async () => {
  const original = globalThis.fetch;
  const calls: string[] = [];
  const figure = { id: "f1", bbox: [100, 200, 400, 500], domain: "circuit" };
  globalThis.fetch = async (url) => {
    calls.push(String(url));
    return Response.json(calls.length === 1 ? { detector_version: 5 }
      : { detector_version: 5, figures: [figure], detection_seconds: 3.25 });
  };
  try {
    assert.deepEqual(await findFigures("document", 0), { figures: [figure], detectionSeconds: 3.25 });
    assert.deepEqual(calls, ["/api/page-detector", "/api/doc/document/page/0/figures"]);
  } finally {
    globalThis.fetch = original;
  }
});

test("a mismatched detection response is rejected before rendering", async () => {
  const original = globalThis.fetch;
  let calls = 0;
  globalThis.fetch = async () => Response.json(++calls === 1
    ? { detector_version: 5 }
    : { figures: [{ id: "false-text-box" }] });
  try {
    await assert.rejects(findFigures("document", 0), /Restart the app/);
    assert.equal(calls, 2);
  } finally {
    globalThis.fetch = original;
  }
});
