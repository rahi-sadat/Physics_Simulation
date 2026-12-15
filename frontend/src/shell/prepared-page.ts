// SPDX-License-Identifier: AGPL-3.0-only
﻿/** Only the initial crop supplied by the page explorer may use its cached result. */
export function preparedPageResult(file: File): string | undefined {
  if (typeof location === "undefined") return;
  const params = new URLSearchParams(location.search);
  if (params.get("embed") !== "overlay" || file.name !== params.get("name")) return;
  const path = params.get("prepared");
  if (path && /^\/api\/doc\/[a-f0-9]+\/page\/\d+\/figure\/f\d+\/prepare\?/.test(path)) return path;
}
