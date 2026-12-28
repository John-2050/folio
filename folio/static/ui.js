import { icons } from "./icons.js";
export const $ = (s) => document.querySelector(s),
  main = $("main"),
  modal = $("dialog");
export const esc = (v) =>
  String(v ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
export const icon = (name) =>
  `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${icons[name] || ""}</svg>`;
export const btn = (action, label, glyph = "", style = "", id = "") =>
  `<button type="button" class="${style}" data-action="${action}" data-id="${esc(id)}">${glyph ? icon(glyph) : ""}${label}</button>`;
export const input = (name, label, value = "", type = "text", attr = "") =>
  `<label>${label}<input name="${name}" type="${type}" value="${esc(value)}" ${attr}></label>`;
export const option = (key, text, selected) =>
  `<option value="${esc(key)}" ${key === selected ? "selected" : ""}>${esc(text)}</option>`;
export const select = (name, label, options, value) =>
  `<label>${label}<select name="${name}">${Object.entries(options)
    .map(([key, text]) => option(key, text, value))
    .join("")}</select></label>`;
export const field = (name, value) =>
  `<div class="field"><span>${name}</span><strong>${esc(value ?? "—")}</strong></div>`;
export const time = (t) =>
  t
    ? new Date(t * 1000).toLocaleString(undefined, {
        dateStyle: "medium",
        timeStyle: "short",
      })
    : "Never";
export const dim = (d) => `${d.width} × ${d.height}`;
export const glyph = {
  photos: "app-window",
  calendar: "calendar-days",
  usage: "chart-pie",
  feed: "newspaper",
  month: "calendar-days",
  weather: "monitor",
  text: "type",
  values: "hash",
};
export const kind = {
  news: "News",
  photos: "iCloud Photos",
  ics: "iCal / Google Calendar",
  json: "Static JSON",
  http: "HTTP JSON",
  feed: "RSS / Atom",
  webhook: "Webhook",
  connector: "Local connector",
  sample: "Sample data",
};
export const data = { state: null };
export const find = (type, id) => data.state[type].find((r) => r.id === id);
export const names = (items) =>
  Object.fromEntries(items.map((i) => [i.id, i.name]));
export const sourceOf = (e) => find("sources", e.source);
export const status = (e) => {
  const src = sourceOf(e);
  return src?.error
    ? "Error"
    : src?.updated
      ? src.kind === "sample"
        ? "Sample"
        : "Ready"
      : "Set up";
};
export const badge = (text) =>
  `<span class="badge ${text === "Error" ? "bad" : ["Ready", "Online"].includes(text) ? "good" : ""}">${text}</span>`;
export const form = () => Object.fromEntries(new FormData($("dialog form")));
export const submit = (label) =>
  `<button class="primary" type="submit">${label}</button>`;
export function dialog(title, body, submitFn) {
  modal.innerHTML = `<div class="bar"><h2>${title}</h2>${btn("close", "Close", "x", "plain")}</div><form>${body}<div class="error" role="alert"></div></form>`;
  if (!modal.open) modal.showModal();
  modal.querySelector("form").onsubmit = (event) => {
    event.preventDefault();
    if (submitFn) perform(submitFn);
  };
}
let timer;
export function notice(message) {
  const el = $("#notice");
  el.textContent = message;
  el.classList.add("shown");
  clearTimeout(timer);
  timer = setTimeout(() => el.classList.remove("shown"), 3800);
}
export async function perform(action) {
  try {
    await action();
  } catch (err) {
    if (modal.open) modal.querySelector(".error").textContent = err.message;
    else notice(err.message);
  }
}
export async function api(path, body) {
  let response;
  try {
    response = await fetch("/admin/" + path, {
      method: body ? "POST" : "GET",
      headers: {
        "X-Folio": "1",
        ...(body instanceof FormData
          ? {}
          : { "Content-Type": "application/json" }),
      },
      body: body instanceof FormData ? body : JSON.stringify(body),
    });
  } catch {
    throw new Error("Server unreachable. Check your network connection.");
  }
  if (response.status === 401 && path !== "login" && data.state) {
    location.reload();
    throw new Error("Session expired.");
  }
  const result = await response.json();
  if (!response.ok)
    throw Object.assign(
      new Error(
        path === "login" && response.status === 401
          ? "Check your username and password."
          : result.error,
      ),
      { status: response.status },
    );
  return result;
}
export async function load() {
  data.state = await api("state");
}
export const actions = {};
const tips = {
  screenChoices: "Choose a preset, combine modules or open the designer.",
  playlist: "Choose which screens appear and how they cycle.",
  applyPreset: "Queue this screen for the display’s next check-in.",
  editScreen: "Edit the layout and its module settings.",
  favorite: "Pin this preset to the front of the list.",
  layout: "Rearrange the current modules into this layout.",
  quick: "Create a new screen from the modules you choose.",
  add: "Place another copy of this module on the canvas.",
  remove: "Remove the selected layer. Undo restores it.",
  save: "Save a draft or template in My designs.",
  duplicate: "Start a separate copy of this design.",
  preview: "Check the rendered image and warnings before publishing.",
  publish: "Choose a display or playlist for this preview.",
  actual: "View the screen at its native pixel size.",
  fit: "Fit the entire display into the canvas.",
  snap: "Align moving and resizing to an eight-pixel grid.",
  guides: "Show the layout grid on the canvas.",
  zoom: "View the full-size image and swipe to pan.",
  account: "Change your welcome photo and manage sign-in.",
  connect: "Edit this module’s settings and see its presets.",
  install: "Set up this module in Folio.",
  galleryInstall: "Check compatibility and install this module.",
  myDesigns: "Open your saved screens, drafts and templates.",
  agent: "Connect an AI assistant to create drafts.",
  developModule:
    "Create a module with your assistant and review a preview before installing.",
  advanced:
    "Configure the display, check its connection and view device history.",
  viewModule: "Preview and edit this draft before installing it.",
  reload: "Refresh the latest display and module status.",
};
function labelButtons(root) {
  for (const button of root.querySelectorAll("button[data-action]")) {
    const name = button.textContent.trim();
    button.title = tips[button.dataset.action] || name;
    if (name) button.setAttribute("aria-label", name);
  }
}
new MutationObserver((changes) => {
  for (const change of changes)
    for (const node of change.addedNodes)
      if (node instanceof Element) labelButtons(node.parentElement || node);
}).observe(document.body, { subtree: true, childList: true });
document.addEventListener("click", (event) => {
  const button = event.target.closest("[data-action]");
  if (button)
    perform(() => actions[button.dataset.action](button.dataset.id, button));
});
actions.close = () => modal.close();
modal.addEventListener("close", () => modal.replaceChildren());
