import {
  $,
  main,
  modal,
  esc,
  icon,
  btn,
  input,
  select,
  field,
  dim,
  glyph,
  status,
  badge,
  dialog,
  submit,
  form,
  notice,
  actions,
  data,
  find,
  sourceOf,
  load,
  api,
  perform,
} from "./ui.js";
const layouts = {
  "Full screen": "square",
  "Vertical split": "panel-left",
  "Horizontal split": "panel-top",
  "2 × 2 grid": "layout-grid",
  "Sidebar + main": "panel-left",
  "Header + body": "panel-top",
  "Calendar + stats": "calendar-days",
};
let savedLayout,
  previous,
  design,
  selected = 0,
  screen = null,
  base = null,
  history = [],
  future = [],
  snap = true,
  guides = true,
  zoom = 0,
  review,
  serial = 0,
  timer,
  drag;
const ext = (m) => find("extensions", m.extension);
const current = () => design.modules[selected];
const clone = (v) => structuredClone(v);
const blank = () => ({
  width: 800,
  height: 480,
  name: "Untitled screen",
  modules: [],
});
function reset(next, id = null, rev = null) {
  design = clone(next);
  savedLayout = JSON.stringify(next);
  selected = 0;
  screen = id;
  base = rev;
  history = [];
  future = [];
  review = null;
  zoom = 0;
}
const draftKey = () => "folio-design:" + data.state.user;
const dirty = () => design && JSON.stringify(design) !== savedLayout;
function persist() {
  try {
    localStorage.setItem(
      draftKey(),
      JSON.stringify({ design, screen, base, savedLayout, previous }),
    );
  } catch {
    notice("Browser storage is full. Save the draft in Folio.");
  }
}
function statusLine() {
  const published = base ? "Revision " + base.slice(0, 7) : "Unpublished";
  $("#draftState").textContent =
    (dirty() ? "Edited · autosaved" : "Saved") + " · " + published;
  $("#restore").hidden = !previous;
}
export function open(next, id, rev, duplicate = false) {
  if (!design) restoreDraft();
  if (dirty() && !duplicate) {
    if (!confirm("Open another screen? Your edits will move to Restore draft."))
      return;
    previous = { design, screen, base, savedLayout };
  }
  reset(next, id, rev);
  if (duplicate) savedLayout = "";
  persist();
  if (location.hash === "#Designer") designer();
  else location.hash = "Designer";
}
function change(fn) {
  history.push(clone(design));
  if (history.length > 60) history.shift();
  future = [];
  fn();
  refresh();
}
function fresh(extension, x, y, w, h) {
  return {
    extension,
    x,
    y,
    w,
    h,
    font: "Sans",
    scale: 100,
    padding: 18,
    foreground: 0,
    background: 255,
    border: "none",
    mode: "mono",
    overflow: "warn",
    refresh: "automatic",
    view: "day",
    start: 7,
    end: 22,
  };
}
function layoutBoxes(key, { width: w, height: h }) {
  const mid = Math.floor(w / 2),
    half = Math.floor(h / 2),
    side = Math.round(w * 0.27),
    head = Math.round(h * 0.2);
  const boxes = {
    "Full screen": [[0, 0, w, h]],
    "Vertical split": [
      [0, 0, mid, h],
      [mid, 0, w - mid, h],
    ],
    "Horizontal split": [
      [0, 0, w, half],
      [0, half, w, h - half],
    ],
    "2 × 2 grid": [
      [0, 0, mid, half],
      [mid, 0, w - mid, half],
      [0, half, mid, h - half],
      [mid, half, w - mid, h - half],
    ],
    "Sidebar + main": [
      [0, 0, side, h],
      [side, 0, w - side, h],
    ],
    "Header + body": [
      [0, 0, w, head],
      [0, head, w, h - head],
    ],
    "Calendar + stats": [
      [0, 0, Math.round(w * 0.62), h],
      [Math.round(w * 0.62), 0, w - Math.round(w * 0.62), h],
    ],
  };
  return boxes[key];
}
export function quickLayout(key, device, ids) {
  const size = { width: device?.width || 800, height: device?.height || 480 };
  const modules = layoutBoxes(key, size).map((box, i) => {
    const item = fresh(ids[i], ...box);
    if (i === 1 && key === "Vertical split") item.border = "left";
    return item;
  });
  return {
    ...size,
    modules,
    name: ids
      .map((id) => ext({ extension: id }).name)
      .join(" + ")
      .slice(0, 64),
  };
}
function layout(key) {
  const boxes = layoutBoxes(key, design);
  let modules = data.state.extensions;
  if (!modules.length)
    throw Error("Add a module from your library or try a sample screen.");
  if (key === "Calendar + stats") {
    modules = ["calendar", "usage"].map((r) =>
      modules.find((e) => e.manifest.renderer === r),
    );
    if (modules.some((e) => !e))
      throw Error("This layout needs Calendar and Token usage modules.");
  }
  change(() => {
    design.modules = boxes.map((box, i) => {
      const old = design.modules[i],
        id =
          key === "Calendar + stats"
            ? modules[i].id
            : old?.extension || modules[i % modules.length].id;
      const m = fresh(id, ...box);
      if (old && old.extension === id)
        Object.assign(m, old, { x: box[0], y: box[1], w: box[2], h: box[3] });
      if (
        i === 1 &&
        ["Calendar + stats", "Vertical split", "Sidebar + main"].includes(key)
      )
        m.border = "left";
      return m;
    });
    selected = 0;
  });
}
function add(id, x = 0, y = 0) {
  const w = Math.min(design.width, 320),
    h = Math.min(design.height, 240);
  if (design.modules.length >= 24)
    throw Error("A screen can contain up to 24 modules.");
  if (!design.modules.length)
    return change(() => {
      design.modules.push(fresh(id, 0, 0, design.width, design.height));
      selected = 0;
    });
  change(() => {
    design.modules.push(
      fresh(
        id,
        Math.min(x, design.width - w),
        Math.min(y, design.height - h),
        w,
        h,
      ),
    );
    selected = design.modules.length - 1;
  });
}
function library() {
  const extensions = data.state.extensions;
  return `<aside class="library"><div class="heading">Drag and drop modules ${btn("pickModule", "Add", "plus", "plain")}</div>
<div class="list">${extensions.map((e) => `<button class="module ${current()?.extension === e.id ? "active" : ""}" draggable="true" data-action="add" data-id="${e.id}">${icon("grip-vertical")}<span class="tile">${icon(glyph[e.manifest.renderer])}</span><span>${esc(e.name)}<small>${esc(sourceOf(e)?.updated ? (e.manifest.renderer === "calendar" ? "Calendar · live" : "Connected") : "Set up module")}</small></span></button>`).join("") || "<p>Your module library is empty.</p>"}</div>
<div class="heading">Layouts</div><div class="layouts">${Object.keys(layouts)
    .map((key) => btn("layout", key, layouts[key], "plain", key))
    .join("")}</div>
<div class="heading">Layers</div><div id="layers"></div><div class="library-footer">${btn("myDesigns", "My designs", "layers", "plain")}</div></aside>`;
}
function inspector() {
  const m = current(),
    e = m && ext(m);
  if (!e) return "<p>Select a module to edit its properties.</p>";
  const num = (name, title, min, max) =>
    input(name, title, m[name], "number", `min="${min}" max="${max}"`);
  const choice = (name, title, values) =>
    select(
      name,
      title,
      Object.fromEntries(
        values.map((v) => [v, v[0].toUpperCase() + v.slice(1)]),
      ),
      m[name],
    );
  return `<div class="heading">Properties</div>
<div class="section"><div class="title">${icon(glyph[e.manifest.renderer])}${esc(e.name)} ${badge(status(e))}</div>
${select("extension", "Module", Object.fromEntries(data.state.extensions.map((e) => [e.id, e.name])), m.extension)}
${data.state.admin ? btn("connect", "Configure", "settings-2", "plain", e.id) : ""}</div>
<div class="section"><h3>Position & size</h3>
<div class="pair">${num("x", "X", -2560, 2560)}${num("y", "Y", -2560, 2560)}${num("w", "Width", 24, 2560)}${num("h", "Height", 24, 2560)}</div>
<div class="align">${["Left", "Right", "Top", "Bottom"].map((name, i) => btn("align", name, ["align-start-vertical", "align-end-vertical", "align-start-horizontal", "align-end-horizontal"][i], "plain", name)).join("")}</div></div>
${e.manifest.renderer === "calendar" ? `<div class="section"><h3>Calendar</h3>${choice("view", "View", ["day", "agenda", "week", "upcoming", "classic"])}${["day", "classic"].includes(m.view) ? `<div class="pair">${num("start", "Start hour", 0, 23)}${num("end", "End hour", 1, 24)}</div>` : ""}</div>` : ""}
<div class="section"><h3>Appearance</h3><div class="pair">${choice("font", "Font", ["Sans", "Serif", "Mono"])}${num("scale", "Scale %", 70, 160)}${num("padding", "Padding", 0, 100)}${choice("border", "Border", ["none", "line", "left", "double"])}${num("foreground", "Ink 0–255", 0, 255)}${num("background", "Paper 0–255", 0, 255)}</div>
${choice("mode", "Output", ["mono", "dither", "gray"])}${choice("overflow", "Overflow", ["warn", "shrink", "ellipsis"])}${select("refresh", "Refresh", { automatic: "On check-in", publish: "On publish only" }, m.refresh)}</div>
<div class="section"><div class="row">${btn("layer", "Forward", "arrow-up", "", 1)}${btn("layer", "Backward", "arrow-down", "", -1)}</div></div>`;
}
function fit() {
  const stage = $("#stage"),
    paper = $("#paper");
  if (!stage) return;
  let ratio =
    zoom ||
    Math.min(
      (stage.clientWidth - 56) / design.width,
      (stage.clientHeight - 64) / design.height,
      1.5,
    );
  ratio = Math.max(0.15, ratio);
  paper.style.width = design.width * ratio + "px";
  paper.style.height = design.height * ratio + "px";
  $("#ratio").textContent = Math.round(ratio * 100) + "%";
}
function handles() {
  $("#overlay").innerHTML = design.modules
    .map(
      (m, i) =>
        `<div class="box ${selected === i ? "selected" : ""}" data-index="${i}" style="left:${(m.x / design.width) * 100}%;top:${(m.y / design.height) * 100}%;width:${(m.w / design.width) * 100}%;height:${(m.h / design.height) * 100}%">${i === selected ? '<span class="handle" aria-label="Resize module"></span>' : ""}</div>`,
    )
    .join("");
}
function panels() {
  document
    .querySelectorAll(".module")
    .forEach((el) =>
      el.classList.toggle("active", el.dataset.id === current()?.extension),
    );
  $("#inspector").innerHTML = inspector();
  $("#layers").innerHTML = design.modules
    .map((m, i) =>
      btn(
        "select",
        esc(ext(m)?.name),
        glyph[ext(m)?.manifest.renderer],
        selected === i ? "active plain" : "plain",
        i,
      ),
    )
    .reverse()
    .join("");
  handles();
}
function refresh() {
  persist();
  statusLine();
  review = null;
  $("#screenName").value = design.name;
  $("#undo").disabled = !history.length;
  $("#redo").disabled = !future.length;
  $("#remove").disabled = !design.modules.length;
  $("#size").textContent = dim(design);
  $('[data-action="resolution"]').lastChild.textContent = dim(design);
  $("#publish").disabled = true;
  $("#preview").disabled = !design.modules.length;
  $("#message").textContent = design.modules.length
    ? "Rendering…"
    : "Add a module to start.";
  $("#paper").classList.toggle("empty", !design.modules.length);
  $("#render").hidden =
    !design.modules.length || !$("#render").hasAttribute("src");
  panels();
  fit();
  clearTimeout(timer);
  serial++;
  if (design.modules.length)
    timer = setTimeout(() => perform(() => render(false)), 100);
}
async function render(final) {
  const n = ++serial;
  clearTimeout(timer);
  const result = await api("preview" + (final ? "" : "?live=1"), design).catch(
    (err) => {
      if (n === serial && $("#message"))
        $("#message").textContent = err.message;
      throw err;
    },
  );
  if (n !== serial || !$("#paper")) return;
  $("#render").src = "data:image/png;base64," + result.image;
  $("#render").hidden = false;
  document.querySelectorAll(".box").forEach((el, i) =>
    el.classList.toggle(
      "problem",
      result.warnings.some((w) => w.index === i),
    ),
  );
  $("#message").innerHTML = result.warnings.length
    ? `<span class="warning">${icon("circle-alert")} ${result.warnings.map((w) => esc(w.message)).join(" · ")}</span>`
    : `${icon("check")} ${final ? "Preview ready" : "Live preview"} · ${result.duration} ms`;
  if (final) {
    review = result;
    $("#publish").disabled = result.invalid;
    dialog(
      "Preview render",
      `<div class="preview"><img alt="Final image" src="${$("#render").src}" width="${design.width}" height="${design.height}"></div>
<div class="row">${dim(design)} px · ${result.duration} ms ${btn("actual", "True size", "maximize", "plain")}</div>
${result.warnings.map((w) => `<p class="warning">${esc(ext(design.modules[w.index]).name)} · ${esc(w.message)}</p>`).join("")}
<div class="row">${btn("close", "Back to editor")}${result.invalid ? "Resolve the errors to publish." : btn("publish", "Publish to display / playlist", "send", "primary")}</div>`,
    );
  }
}
function restoreDraft() {
  const saved =
    localStorage.getItem(draftKey()) || sessionStorage.getItem(draftKey());
  if (!saved) return;
  try {
    const draft = JSON.parse(saved);
    if (
      draft.design.modules.every((m) => ext(m)) &&
      (!draft.screen || find("screens", draft.screen))
    ) {
      reset(draft.design, draft.screen, draft.base);
      savedLayout = draft.savedLayout ?? savedLayout;
      previous = draft.previous;
    }
  } catch {
    notice("The previous draft could not be restored.");
  }
}
export function designer() {
  if (!design) restoreDraft();
  if (!design) {
    const defaultScreen = data.state.screens[0];
    if (defaultScreen)
      reset(defaultScreen.layout, defaultScreen.id, defaultScreen.current);
    else reset(blank());
  }
  main.className = "designer";
  main.innerHTML = `<div class="toolbar"><div class="row file-tools"><a class="plain" href="#Home" aria-label="Display home">${icon("panels-top-left")}</a><input id="screenName" maxlength="64" aria-label="Screen name">
${btn("save", "Save", "save", "plain")}${btn("duplicate", "Duplicate", "copy", "plain")}</div>
<div class="row"><button class="plain" data-action="undo" id="undo">${icon("undo-2")}Undo</button><button class="plain" data-action="redo" id="redo">${icon("redo-2")}Redo</button>
<button data-action="remove" id="remove" class="plain">${icon("trash-2")}Remove</button>${data.state.admin ? btn("agent", "AI Designer", "blocks", "plain") : ""}
<button data-action="preview" id="preview">${icon("eye")}Preview render</button><button data-action="publish" id="publish" class="primary">${icon("send")}Publish</button></div></div>
<div class="draft-line"><span id="draftState"></span><button data-action="restore" id="restore" class="plain">Restore draft</button><div class="mobile-controls">${btn("toggleModules", "Modules", "blocks")}${btn("toggleProperties", "Properties", "settings-2")}${btn("zoom", "Zoom", "maximize")}</div></div><div class="workspace">${library()}<div class="center">
<div class="tools">${btn("resolution", dim(design), "monitor", "plain")}<span id="size"></span>
${btn("snap", "Snap", "grid-3x3", snap ? "active plain" : "plain")}${btn("guides", "Guides", "square-dashed", guides ? "active plain" : "plain")}
<div class="spacer"></div>${btn("fit", "Fit", "maximize", "plain")}${btn("actual", "1:1", "", "plain")}<span id="ratio"></span></div>
<div id="stage"><div id="paper" class="${guides ? "guides" : ""}"><img id="render" draggable="false" alt="Display preview"><div id="overlay"></div>
<div class="welcome"><h2>Start a screen</h2><p>Drag a module here or choose a layout.</p>${data.state.admin ? btn("sample", "Try calendar + stats", "calendar-days", "primary") : ""}</div></div></div>
<div class="foot"><span id="message"></span><span>Pixels · PNG</span></div></div>
<aside id="inspector"></aside></div>`;
  $("#screenName").onchange = (e) =>
    change(() => (design.name = e.target.value.trim() || "Untitled screen"));
  $("#inspector").onchange = (e) => {
    const el = e.target;
    if (!el.name) return;
    if (!el.reportValidity() || el.value === "") {
      panels();
      return;
    }
    const value = el.type === "number" ? Number(el.value) : el.value;
    if (
      (el.name === "end" && value <= current().start) ||
      (el.name === "start" && value >= current().end)
    ) {
      notice("End hour must follow start hour.");
      panels();
      return;
    }
    change(() => (current()[el.name] = value));
  };
  $("#stage").ondragover = (e) => e.preventDefault();
  $("#stage").ondrop = (e) => {
    e.preventDefault();
    const id = e.dataTransfer.getData("text/plain"),
      rect = $("#paper").getBoundingClientRect();
    if (find("extensions", id))
      add(
        id,
        Math.max(
          0,
          Math.round(((e.clientX - rect.left) * design.width) / rect.width),
        ),
        Math.max(
          0,
          Math.round(((e.clientY - rect.top) * design.height) / rect.height),
        ),
      );
  };
  document
    .querySelectorAll(".module")
    .forEach(
      (el) =>
        (el.ondragstart = (e) =>
          e.dataTransfer.setData("text/plain", el.dataset.id)),
    );
  if (matchMedia("(max-width: 960px)").matches) {
    $(".library").classList.add("collapsed");
    $("#inspector").classList.add("collapsed");
  }
  $("#overlay").onpointerdown = startDrag;
  $("#stage").onpointermove = moveDrag;
  $("#stage").onpointerup = stopDrag;
  $("#stage").onpointercancel = stopDrag;
  refresh();
}
function startDrag(e) {
  const box = e.target.closest(".box");
  if (!box || e.button !== 0) return;
  e.preventDefault();
  selected = Number(box.dataset.index);
  drag = {
    x: e.clientX,
    y: e.clientY,
    m: clone(current()),
    resize: e.target.classList.contains("handle"),
    tap: e.pointerType === "touch" && !e.target.classList.contains("handle"),
    before: clone(design),
  };
  $("#stage").setPointerCapture(e.pointerId);
  panels();
}
function moveDrag(e) {
  if (!drag) return;
  const r = $("#paper").getBoundingClientRect(),
    m = current(),
    a = drag.m;
  const dx = ((e.clientX - drag.x) * design.width) / r.width,
    dy = ((e.clientY - drag.y) * design.height) / r.height;
  const grid = (v) => (snap ? Math.round(v / 8) * 8 : Math.round(v));
  if (Math.hypot(e.clientX - drag.x, e.clientY - drag.y) > 6) drag.tap = false;
  if (drag.resize) {
    m.w = Math.max(24, Math.min(design.width - a.x, grid(a.w + dx)));
    m.h = Math.max(24, Math.min(design.height - a.y, grid(a.h + dy)));
  } else {
    m.x = Math.max(0, Math.min(design.width - a.w, grid(a.x + dx)));
    m.y = Math.max(0, Math.min(design.height - a.h, grid(a.y + dy)));
  }
  handles();
}
function stopDrag(e) {
  if (!drag) return;
  if (JSON.stringify(drag.before) !== JSON.stringify(design)) {
    history.push(drag.before);
    future = [];
    refresh();
  }
  const zoomTap = drag.tap && e.type === "pointerup";
  drag = null;
  if (zoomTap) actions.zoom();
}
window.addEventListener("resize", fit);
Object.assign(actions, {
  restore: () => {
    if (
      !previous ||
      (dirty() && !confirm("Swap this screen with your previous draft?"))
    )
      return;
    const old = previous;
    previous = { design, screen, base, savedLayout };
    reset(old.design, old.screen, old.base);
    savedLayout = old.savedLayout;
    designer();
  },
  toggleModules: () => $(".library").classList.toggle("collapsed"),
  toggleProperties: () => $("#inspector").classList.toggle("collapsed"),
  zoom: () => {
    if (!$("#render").src)
      return notice("Wait for the preview to finish rendering.");
    dialog(
      "Screen preview",
      `<div class="preview actual zoom-paper"><img alt="Full size display preview" src="${$("#render").src}" width="${design.width}" height="${design.height}"></div><p>Swipe to pan. Tap the image to return to editing.</p>`,
    );
    $(".zoom-paper img").onclick = () => modal.close();
  },
  pickModule: () =>
    dialog(
      "Add a module",
      data.state.extensions
        .map((e) =>
          btn(
            "insert",
            esc(e.name),
            glyph[e.manifest.renderer],
            "module",
            e.id,
          ),
        )
        .join("") || "<p>No modules in your library yet.</p>",
    ),
  insert: (id) => {
    modal.close();
    add(id);
  },
  add: (id) => {
    const existing = design.modules.findIndex((m) => m.extension === id);
    if (existing >= 0) actions.select(existing);
    else add(id);
  },
  layout,
  select: (i) => {
    selected = Number(i);
    panels();
  },
  undo: () => {
    if (history.length) {
      future.push(design);
      design = history.pop();
      selected = 0;
      refresh();
    }
  },
  redo: () => {
    if (future.length) {
      history.push(design);
      design = future.pop();
      selected = 0;
      refresh();
    }
  },
  remove: () =>
    change(() => {
      design.modules.splice(selected, 1);
      selected = 0;
    }),
  layer: (v) =>
    change(() => {
      const target = Math.max(
        0,
        Math.min(design.modules.length - 1, selected + Number(v)),
      );
      design.modules.splice(target, 0, ...design.modules.splice(selected, 1));
      selected = target;
    }),
  align: (side) =>
    change(() => {
      const m = current();
      if (side === "Left") m.x = 0;
      if (side === "Top") m.y = 0;
      if (side === "Right") m.x = design.width - m.w;
      if (side === "Bottom") m.y = design.height - m.h;
    }),
  snap: (_, b) => {
    snap = !snap;
    b.classList.toggle("active", snap);
  },
  guides: (_, b) => {
    guides = !guides;
    b.classList.toggle("active", guides);
    $("#paper").classList.toggle("guides", guides);
  },
  fit: () => {
    zoom = 0;
    fit();
  },
  actual: () => {
    if (modal.open) $(".preview").classList.toggle("actual");
    else {
      zoom = 1;
      fit();
    }
  },
  preview: () => render(true),
  duplicate: () =>
    open(
      { ...design, name: (design.name + " copy").slice(0, 64) },
      null,
      null,
      true,
    ),
  new: () => open(blank()),
  save: () =>
    dialog(
      "Save layout",
      input("name", "Name", design.name) +
        select(
          "type",
          "Save as",
          { draft: "Draft", template: "Reusable template" },
          "draft",
        ) +
        submit("Save layout"),
      async () => {
        const f = form();
        await api("design", {
          ...design,
          name: f.name,
          template: f.type === "template",
        });
        await load();
        modal.close();
        design.name = f.name;
        savedLayout = JSON.stringify(design);
        persist();
        statusLine();
        $("#screenName").value = design.name;
        notice("Saved in My designs.");
      },
    ),
  resolution: () =>
    dialog(
      "Display size",
      select(
        "display",
        "Display",
        {
          "": "Custom size",
          ...Object.fromEntries(
            data.state.devices.map((d) => [d.id, d.name + " · " + dim(d)]),
          ),
        },
        "",
      ) +
        input("width", "Width", design.width, "number", "min=160 max=2560") +
        input("height", "Height", design.height, "number", "min=120 max=2560") +
        submit("Apply size"),
      () => {
        const f = form(),
          device = find("devices", f.display);
        change(() => {
          design.width = device?.width || Number(f.width);
          design.height = device?.height || Number(f.height);
        });
        modal.close();
      },
    ),
  publish: () => {
    if (!review?.ticket || review.invalid)
      throw Error("Preview a valid render first.");
    const devices = data.state.devices.filter(
      (d) => d.width === design.width && d.height === design.height,
    );
    const playlist =
      base && data.state.playlists.find((p) => p.revisions.includes(base));
    dialog(
      "Publish screen",
      `<p>${esc(design.name)} · ${dim(design)}</p>${input("playlist", "Playlist name (optional)", playlist?.name || "", "text", 'list="playlists"')}<datalist id="playlists">${data.state.playlists.map((p) => optionFor(p.name)).join("")}</datalist>
<div id="assignmentSummary"></div>${devices.map((d) => `<label class="check"><input type="checkbox" name="device" value="${d.id}" ${base && (d.revision === base || (d.playlist === playlist?.id && playlist)) ? "checked" : ""}>${esc(d.name)}</label>`).join("") || "No matching displays. Assign later in Screens."}
${review.warnings.length ? '<label class="check"><input type="checkbox" name="ack" required>Accept the preview warnings</label>' : ""}${submit("Publish screen")}`,
      async () => {
        const f = form();
        const res = await api("publish", {
          ticket: review.ticket,
          screen,
          base,
          playlist: f.playlist,
          devices: new FormData($("dialog form")).getAll("device"),
          acknowledge: !!f.ack,
        });
        screen = res.screen;
        base = res.revision;
        savedLayout = JSON.stringify(design);
        persist();
        statusLine();
        await load();
        modal.close();
        review = null;
        $("#publish").disabled = true;
        notice("Published. Assigned displays will update on check-in.");
      },
    );
    const summarize = () => {
      const name = $('[name="playlist"]').value.trim();
      const target = data.state.playlists.find((p) => p.name === name);
      const selected = new Set(new FormData($("dialog form")).getAll("device"));
      target?.displays.forEach((id) => selected.add(id));
      const labels = [...selected].map(
        (id) => find("devices", id)?.name || "Another display",
      );
      const action = target?.revisions.includes(base)
        ? "Replace the previous revision in " + name
        : name
          ? "Add to " + name
          : selected.size
            ? "Replace the display assignment"
            : "Publish to the library";
      $("#assignmentSummary").textContent =
        action + " · " + (labels.join(", ") || "No displays assigned");
    };
    $("dialog form").oninput = summarize;
    summarize();
  },
  sample: async () => {
    const source = await api("sources/new", { name: "Demo", kind: "sample" });
    await api("refresh/" + source.id, {});
    const modules = [];
    for (const renderer of ["calendar", "usage"]) {
      const manifest = data.state.gallery.find((m) => m.renderer === renderer);
      const { ticket } = await api("review", { manifest });
      const { id } = await api("install", {
        ticket,
        name: manifest.name,
        source: source.id,
      });
      modules.push(id);
    }
    await load();
    open({
      ...blank(),
      name: "Daily overview",
      modules: [
        fresh(modules[0], 0, 0, 496, 480),
        { ...fresh(modules[1], 496, 0, 304, 480), border: "left" },
      ],
    });
  },
});
function optionFor(name) {
  return `<option value="${esc(name)}"></option>`;
}
document.addEventListener("keydown", (e) => {
  if (
    !$("#paper") ||
    modal.open ||
    ["INPUT", "SELECT", "TEXTAREA"].includes(e.target.tagName)
  )
    return;
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z") {
    e.preventDefault();
    actions[e.shiftKey ? "redo" : "undo"]();
  } else if (e.key === "Delete" && current()) actions.remove();
  else if (e.key.startsWith("Arrow") && current()) {
    e.preventDefault();
    change(() => {
      const m = current(),
        step = e.shiftKey ? 8 : 1;
      if (e.key === "ArrowRight") m.x += step;
      if (e.key === "ArrowLeft") m.x -= step;
      if (e.key === "ArrowUp") m.y -= step;
      if (e.key === "ArrowDown") m.y += step;
    });
  }
});
