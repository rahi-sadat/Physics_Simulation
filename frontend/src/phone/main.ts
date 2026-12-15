// SPDX-License-Identifier: AGPL-3.0-only
// Phone capture page: opened by scanning the lab's QR code. Takes or picks a photo,
// sends it to the computer, and confirms. Nothing else on the lab is reachable from here.
import "../../public/shared/theme.css";
import "../hub/style.css";
import "./phone.css";
import { brandMark, icon } from "../hub/icons";

const token = new URLSearchParams(location.search).get("t") || "";
const root = document.getElementById("phone")!;
root.innerHTML = `
<main class="ph">
  <header class="ph-top">${brandMark()}<strong>Living Physics</strong></header>
  <section class="ph-card" data-view="pick">
    <h1 class="h3">Send a diagram to your computer</h1>
    <p class="body-sm">Hold the phone flat above the page. Fill the frame with the figure and keep the labels sharp.</p>
    <label class="btn primary lg ph-big">${icon.phone}Take a photo<input type="file" accept="image/*" capture="environment" data-camera></label>
    <label class="btn lg ph-big">${icon.upload}Choose from gallery<input type="file" accept="image/*,application/pdf" data-gallery></label>
  </section>
  <section class="ph-card" data-view="sending" hidden>
    <img alt="Your photo" data-preview>
    <div class="ph-progress"><i data-bar></i></div>
    <p class="body-sm" data-status>Sending…</p>
  </section>
  <section class="ph-card" data-view="done" hidden>
    <svg class="ph-check" viewBox="0 0 64 64" aria-hidden="true"><circle cx="32" cy="32" r="28"/><path d="M20 33l8 8 16-17"/></svg>
    <h1 class="h3">On your computer now</h1>
    <p class="body-sm">Look at the lab: the figure is coming to life there.</p>
    <button class="btn lg ph-big" data-again>${icon.plus}Send another</button>
  </section>
  <p class="caption ph-note">${token ? "This link only works on your Wi-Fi and expires in 30 minutes." : "This page needs the QR code from the lab on your computer."}</p>
</main>`;

const views = [...root.querySelectorAll<HTMLElement>("[data-view]")];
const show = (name: string) => views.forEach((v) => (v.hidden = v.dataset.view !== name));
const status = root.querySelector("[data-status]") as HTMLElement;
const bar = root.querySelector("[data-bar]") as HTMLElement;
const preview = root.querySelector("[data-preview]") as HTMLImageElement;

async function shrink(file: File): Promise<Blob> {
  // Big camera frames are reduced to 2400 px on the phone: faster on Wi-Fi, same detail.
  if (!file.type.startsWith("image/") || file.size < 2_500_000) return file;
  try {
    const bitmap = await createImageBitmap(file);
    const k = Math.min(1, 2400 / Math.max(bitmap.width, bitmap.height));
    const canvas = document.createElement("canvas");
    canvas.width = Math.round(bitmap.width * k);
    canvas.height = Math.round(bitmap.height * k);
    canvas.getContext("2d")!.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
    return await new Promise((r) => canvas.toBlob((b) => r(b || file), "image/jpeg", 0.92));
  } catch {
    return file;
  }
}

function send(file: File) {
  if (!token) return;
  show("sending");
  if (file.type.startsWith("image/")) preview.src = URL.createObjectURL(file);
  preview.hidden = !file.type.startsWith("image/");
  void shrink(file).then((blob) => {
    const form = new FormData();
    const name = blob === file ? file.name : file.name.replace(/\.\w+$/, "") + ".jpg";
    form.append("image", blob, name || "photo.jpg");
    const xhr = new XMLHttpRequest();
    xhr.open("POST", `/api/phone/${encodeURIComponent(token)}/upload`);
    xhr.upload.onprogress = (e) => {
      if (e.lengthComputable) bar.style.transform = `scaleX(${e.loaded / e.total})`;
    };
    xhr.onload = () => {
      if (xhr.status === 200) {
        bar.style.transform = "scaleX(1)";
        setTimeout(() => show("done"), 300);
      } else {
        status.textContent =
          xhr.status === 404
            ? "This link has expired. Scan the QR code on your computer again."
            : "The computer could not read that file. Try another photo.";
        setTimeout(() => show("pick"), 3200);
      }
    };
    xhr.onerror = () => {
      status.textContent = "Could not reach your computer. Are both on the same Wi-Fi?";
      setTimeout(() => show("pick"), 3200);
    };
    xhr.send(form);
  });
}

for (const sel of ["[data-camera]", "[data-gallery]"]) {
  const input = root.querySelector(sel) as HTMLInputElement;
  input.onchange = () => {
    const file = input.files?.[0];
    input.value = "";
    if (file) send(file);
  };
}
(root.querySelector("[data-again]") as HTMLElement).onclick = () => {
  bar.style.transform = "scaleX(0)";
  status.textContent = "Sending…";
  show("pick");
};
