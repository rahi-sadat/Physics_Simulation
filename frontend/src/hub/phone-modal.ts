// SPDX-License-Identifier: AGPL-3.0-only
// "Use your phone camera": show a QR for this computer's phone page, then wait for a photo.
import QRCode from "qrcode";
import { getDoc, phoneInbox, phoneSession, type DocSummary } from "./api";
import { icon } from "./icons";
import { toast } from "./toast";

export async function openPhoneModal(onDoc: (doc: DocSummary) => void) {
  const scrim = document.createElement("div");
  scrim.className = "scrim";
  const modal = document.createElement("section");
  modal.className = "modal";
  modal.setAttribute("role", "dialog");
  modal.setAttribute("aria-modal", "true");
  modal.setAttribute("aria-labelledby", "phone-title");
  modal.innerHTML = `
    <div style="display:flex;align-items:center;gap:12px">
      <h2 id="phone-title" class="h3" style="margin-right:auto">Send a diagram from your phone</h2>
      <button class="btn ghost icon" data-close aria-label="Close">${icon.close}</button>
    </div>
    <p class="body-sm">Scan with your phone camera, then take a photo of the diagram or pick one from your gallery. It opens here on its own.</p>
    <div class="qr"><canvas aria-label="QR code for the phone upload page"></canvas><i class="qr-scan"></i></div>
    <div class="url-box" data-url>Preparing a private link…</div>
    <div class="waiting"><i class="pulse"></i><span data-status>Waiting for a photo</span></div>
    <div class="note-box" data-lan hidden>The lab is running for this computer only, so a phone cannot reach it. Start it with <code>run.ps1 -Lan</code>, keep the phone on the same Wi-Fi, and open this again.</div>`;
  document.body.append(scrim, modal);
  requestAnimationFrame(() => scrim.classList.add("on"));
  let open = true;
  const close = () => {
    open = false;
    scrim.remove();
    modal.remove();
    document.removeEventListener("keydown", onKey);
  };
  const onKey = (e: KeyboardEvent) => e.key === "Escape" && close();
  document.addEventListener("keydown", onKey);
  scrim.onclick = close;
  (modal.querySelector("[data-close]") as HTMLElement).onclick = close;
  (modal.querySelector("[data-close]") as HTMLElement).focus();

  let session: Awaited<ReturnType<typeof phoneSession>>;
  try {
    session = await phoneSession();
  } catch {
    (modal.querySelector("[data-url]") as HTMLElement).textContent =
      "The lab server could not create a phone link.";
    return;
  }
  if (!session.lan_enabled) {
    // Without LAN mode the phone cannot reach this computer: a QR code would only fail.
    modal.querySelector(".body-sm")?.remove();
    modal.querySelector(".qr")?.remove();
    modal.querySelector(".waiting")?.remove();
    modal.querySelector("[data-url]")?.remove();
    (modal.querySelector("[data-lan]") as HTMLElement).hidden = false;
    return;
  }
  const canvas = modal.querySelector("canvas") as HTMLCanvasElement;
  await QRCode.toCanvas(canvas, session.url, {
    width: 432,
    margin: 0,
    errorCorrectionLevel: "M",
    color: { dark: "#0d0d0f", light: "#ffffff" },
  });
  (modal.querySelector("[data-url]") as HTMLElement).textContent = session.url;
  let after = 0;
  const status = modal.querySelector("[data-status]") as HTMLElement;
  // Keep listening after the dialog closes: a click beside it while picking up the
  // phone must not lose the photo. The link itself expires on the server.
  const until = Date.now() + session.expires_seconds * 1000;
  while (Date.now() < until) {
    try {
      const inbox = await phoneInbox(session.token, after);
      after = inbox.next;
      if (inbox.items.length) {
        const item = inbox.items[inbox.items.length - 1];
        status.textContent = `Received ${item.name}`;
        const doc = await getDoc(item.doc_id);
        if (open) close();
        toast("Photo received from your phone");
        onDoc(doc);
        return;
      }
    } catch {
      if (open) status.textContent = "The phone link expired. Close and open this again.";
      return;
    }
    await new Promise((r) => setTimeout(r, 1500));
  }
}
