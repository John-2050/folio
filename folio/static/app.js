import {
  $,
  main,
  modal,
  esc,
  icon,
  btn,
  input,
  select,
  option,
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
  names,
  api,
  perform,
  time,
} from "./ui.js";
import { designer, open, quickLayout } from "./designer.js";
import { agent } from "./agent.js";
const tabs = {
  Home: "monitor",
  Designer: "panels-top-left",
  Playlists: "layers",
  Modules: "blocks",
  Agent: "blocks",
  Admin: "settings-2",
};
const brand = `<a href="#Home" aria-label="Folio home" class="brand"><span>${icon("panels-top-left")}</span>Folio</a>`;
const page = (title, buttons, body) => {
  main.className = "page";
  main.innerHTML = `<div class="bar"><h1>${title}</h1><div class="row">${buttons}</div></div>${body}`;
};
const list = (title, rows, empty) =>
  `<section><h2>${title}</h2>${rows.join("") || `<p>${empty}</p>`}</section>`;
const row = (glyph, title, sub, buttons) =>
  `<div class="record"><span class="tile">${icon(glyph)}</span><div class="info"><strong>${esc(title)}</strong><small>${esc(sub)}</small></div>${buttons}</div>`;
let homeTimer;
function route() {
  clearTimeout(homeTimer);
  const [path, id, extra] = location.hash.slice(1).split("/");
  const tab = path === "agent" ? "Agent" : path;
  const key =
    (Object.hasOwn(tabs, tab) ||
      ["Agent", "Presets", "Account", "Designs", "Setup"].includes(tab)) &&
    (data.state.admin || !["Admin", "Modules", "Agent"].includes(tab))
      ? tab
      : "Home";
  $("header").hidden = false;
  $("footer").hidden = false;
  const github = $("#github-link");
  const repo = data.state.update?.repo || "";
  github.hidden = !/^https:\/\/github\.com\/[\w.-]+\/[\w.-]+$/.test(repo);
  if (!github.hidden) github.href = repo;
  const display =
    find("devices", id) ||
    find("devices", sessionStorage.getItem("display")) ||
    data.state.devices[0];
  $("header").innerHTML = `${brand}<nav>${Object.entries(tabs)
    .filter(
      ([name]) =>
        data.state.admin || !["Modules", "Admin", "Agent"].includes(name),
    )
    .map(
      ([label, glyph]) =>
        `<a href="#${label}" class="${label === key ? "active" : ""}">${icon(glyph)}${label === "Agent" ? "AI Assistant" : label}</a>`,
    )
    .join(
      "",
    )}</nav>${display ? `<a class="device-link" href="#Home/${display.id}">${esc(display.name)} ${battery(display)}</a>` : ""}${btn("account", "Account", "settings-2", "plain")}${btn("logout", "Sign out", "log-out", "plain")}`;
  if (key === "Setup" || (key === "Home" && !data.state.devices.length && !localStorage.getItem("folio-setup-done"))) setupWizard();
  else if (key === "Designer") designer();
  else if (key === "Agent") agent(id !== "screens", page);
  else if (key === "Account") account();
  else if (key === "Designs") designs(display);
  else if (key === "Presets") screenChoices(display, extra);
  else if (key === "Playlists")
    id ? playlistEditor(id, extra) : playlists(display);
  else if (key === "Admin") admin();
  else if (key === "Modules")
    id === "home"
      ? actions.homeAssistant()
      : id === "configure"
        ? configure(extra)
        : id === "install"
          ? configure(null, extra)
          : id === "import"
            ? importModule()
            : extensions();
  else if (id === "details" && find("devices", extra)) detail(extra);
  else if (id === "all") displays();
  else if (id && find("devices", id)) home(find("devices", id));
  else home(display);
}
function setupWizard() {
  page("Welcome to Folio", "", `<section><h2>Get your display ready</h2><p>These steps will help you create your first screen.</p><div class="record"><div class="info"><strong>1. Add your display</strong><small>Register the device and connect it to this Folio server.</small></div>${btn("setupDisplay", "Add display", "plus", "primary")}${btn("displays", "Displays", "monitor")}</div><div class="record"><div class="info"><strong>2. Install modules</strong><small>Choose what you want to show on your screen.</small></div>${btn("setupModules", "Browse modules", "blocks")}</div><div class="record"><div class="info"><strong>3. Create a screen</strong><small>Arrange modules and publish your design.</small></div>${btn("setupDesigner", "Open designer", "panels-top-left")}</div><div class="row">${btn("finishSetup", "Finish setup", "check")}</div></section>`);
}
actions.setupDisplay = () => { localStorage.setItem("folio-setup-done", "1"); actions.device(); };
actions.setupModules = () => { localStorage.setItem("folio-setup-done", "1"); location.hash = "Modules"; };
actions.setupDesigner = () => { localStorage.setItem("folio-setup-done", "1"); location.hash = "Designer"; };
actions.finishSetup = () => { localStorage.setItem("folio-setup-done", "1"); location.hash = "Home"; route(); };
async function reload() {
  await load();
  modal.close();
  route();
}
const loginMessages = {
  failed: "Authentik sign-in failed. Try again or use manual credentials.",
  unlinked: "Sign in manually, then link your Authentik account from Home.",
  linked: "Authentik linked to your account.",
  "linked-elsewhere": "This Authentik identity is linked to another account.",
};
const authMessage =
  loginMessages[new URLSearchParams(location.search).get("auth")];
if (location.search)
  history.replaceState(null, "", location.pathname + location.hash);
async function connectIdentity(link = false) {
  const result = await api("oidc/start", { link });
  location.assign(result.url);
}
function login(site) {
  $("footer").hidden = true;
  main.className = "login";
  main.innerHTML = `<section class="login-card">${brand}
  <div class="portrait">${localStorage.getItem("folio-portrait") ? '<img alt="Profile photo" src="' + esc(localStorage.getItem("folio-portrait")) + '">' : "F"}</div>
  <h1>Welcome back</h1>
  <div id="sign-in"></div><div role="alert" class="error">${esc(authMessage || "")}</div></section>`;
  const formArea = $("#sign-in");
  const back = `<button class="plain" type="button" id="backLogin">Back to sign in</button>`;
  const render = (mode = "choice") => {
    $(".error").textContent = "";
    if (mode === "choice") {
      formArea.innerHTML = `<button type="button" class="primary" id="authentik">${icon("log-in")}Use Authentik to login</button>
      <button id="manual" type="button">Manual credentials</button>
      <button type="button" class="plain" id="recover">Reset login</button>`;
      $("#authentik").onclick = async () => {
        if (!site)
          $(".error").textContent =
            "Set up Authentik in Admin after signing in manually.";
        else if (location.origin !== site) location.assign(site + "/");
        else
          try {
            await connectIdentity();
          } catch (e) {
            $(".error").textContent = e.message;
          }
      };
      $("#manual").onclick = () => render("manual");
      $("#recover").onclick = () => render("reset");
      return;
    }
    const reset = mode === "reset";
    formArea.innerHTML = `<form>${reset ? "<p>Generate a one-time recovery code on the Folio server. It expires in 15 minutes.</p><code>docker compose exec folio python -m folio.recovery admin</code>" + input("code", "Recovery code", "", "password", 'required autocomplete="one-time-code"') : input("username", "Username", localStorage.getItem("folio-username") || "admin", "text", 'required autocomplete="username"')}
    ${input("password", reset ? "New password" : "Password", "", "password", reset ? 'required minlength="12" maxlength="128" autocomplete="new-password"' : 'required autocomplete="current-password"')}
    ${reset ? input("confirm", "Confirm password", "", "password", 'required autocomplete="new-password"') : ""}
    ${submit(reset ? "Reset password" : "Sign in")}${back}</form>`;
    $("#backLogin").onclick = () => render();
    const el = formArea.querySelector("form");
    el.elements[reset ? "code" : "password"].focus();
    el.onsubmit = async (e) => {
      e.preventDefault();
      const credentials = Object.fromEntries(new FormData(el));
      const button = el.querySelector("[type=submit]");
      button.disabled = true;
      try {
        if (reset) {
          if (credentials.password !== credentials.confirm)
            throw Error("The passwords must match.");
          await api("recover", {
            code: credentials.code,
            password: credentials.password,
          });
          render("manual");
          $(".error").textContent =
            "Password changed. Sign in with your new password.";
        } else {
          await api("login", credentials);
          localStorage.setItem("folio-username", credentials.username);
          await load();
          route();
        }
      } catch (error) {
        $(".error").textContent = error.message;
      } finally {
        button.disabled = false;
      }
    };
  };
  render();
  if (authMessage) $(".error").textContent = authMessage;
}
async function start() {
  try {
    await load();
    route();
    if (authMessage) notice(authMessage);
  } catch (err) {
    if (err.status === 401) {
      try {
        login((await api("signin")).site);
        return;
      } catch {}
    }
    main.className = "login";
    main.innerHTML = `<section class="login-card">${brand}<h1>Can’t reach Folio</h1><p>Check the server and network connection.</p><button id="retry" class="primary">Retry</button></section>`;
    $("#retry").onclick = start;
  }
}
actions.logout = async () => {
  await api("logout", {});
  sessionStorage.removeItem("folio-design:" + data.state.user);
  location.reload();
};
window.addEventListener("hashchange", () => {
  window.scrollTo(0, 0);
  if (data.state)
    perform(async () => {
      await load();
      route();
    });
});
start();

function battery(d) {
  const level = d.battery ?? d.estimated_battery ?? null;
  return `<span class="battery"><i style="width:${Math.min(100, level || 0)}%"></i></span>${level != null ? (d.battery == null ? "~" : "") + level + "%" : d.voltage ? d.voltage + " V" : "—"}`;
}
function batteryLabel(d) {
  return d.battery != null
    ? d.battery + "%"
    : d.estimated_battery != null
      ? `~${d.estimated_battery}% · ${d.voltage} V`
      : d.voltage
        ? d.voltage + " V"
        : "—";
}
const descriptions = {
  calendar: "Your upcoming events, through local n8n.",
  usage: "Track the allowance on your Codex account.",
  feed: "Follow a topic with the latest headlines.",
  photos: "Rotate selected pictures from iCloud Photos.",
  text: "Show a short message or reminder.",
  values: "Put your own measurements on display.",
};
let catalogue;
function extensions() {
  const installed = data.state.extensions;
  const local = [
    ...installed.map((e) => ({
      ...e,
      installed: true,
      renderer: e.manifest.renderer,
    })),
    ...data.state.gallery.filter(
      (m) => !installed.some((e) => e.manifest.id === m.id),
    ),
  ];
  const known = new Set(
    installed.map((e) => e.manifest.repository).filter(Boolean),
  );
  const attached = (key) =>
    key && installed.find((e) => sourceOf(e)?.native?.key === key);
  page(
    "Modules",
    btn(
      "developModule",
      "Develop a new module using your AI assistant?",
      "blocks",
      "primary develop-button",
    ) + btn("import", "Import", "upload"),
    `<div class="catalog-tools"><label class="search-box">${icon("blocks")}<input id="filterModules" placeholder="Search modules" type="search" aria-label="Search modules"></label><div class="row">${["All", "Installed", "Available"].map((name, i) => btn("filterModules", name, "", i ? "" : "active", name)).join("")}</div></div>
    <div class="gallery module-library"></div><p id="catalogNote" role="status"></p>`,
  );
  const area = $(".module-library");
  const active = new Set(
    data.state.devices.flatMap(
      (d) => find("playlists", d.playlist)?.revisions || [d.revision],
    ),
  );
  const inUse = new Set(
    data.state.screens
      .filter((s) => active.has(s.current))
      .flatMap((s) => s.layout.modules.map((m) => m.extension)),
  );
  let filter = "All",
    search = "",
    remote = catalogue || [],
    pictures = {};
  const thumbs = {};
  function draw() {
    if (!area.isConnected) return;
    const items = [
      ...local,
      ...[...data.state.extras, ...remote].filter(
        (m) => !known.has(m.repository) && !attached(m.adapter),
      ),
    ].filter(
      (m) =>
        (filter === "All" || (filter === "Installed") === !!m.installed) &&
        m.name.toLowerCase().includes(search.toLowerCase()),
    );
    area.innerHTML =
      items
        .map((m) => {
          const src = m.installed && sourceOf(m);
          const preview =
            thumbs[m.id] ||
            (m.image
              ? "/admin/thumbnail/" + m.image
              : pictures[m.adapter || m.renderer]
                ? "data:image/png;base64," + pictures[m.adapter || m.renderer]
                : "");
          const available =
            m.installed || m.renderer || m.adapter || m.repository;
          const action = m.installed
            ? btn("connect", "Configure", "settings-2", "", m.id)
            : m.renderer
              ? btn("install", "Install", "plus", "", m.renderer)
              : available
                ? btn("galleryInstall", "Install", "plus", "", m.id)
                : '<button type="button" disabled title="No local implementation is available yet">Unavailable</button>';
          const detail = m.installed
            ? src?.updated
              ? "Updated " + time(src.updated)
              : "Setup required"
            : m.description ||
              descriptions[m.renderer] ||
              "Check compatibility in Folio.";
          const label = m.installed
            ? inUse.has(m.id)
              ? "On display"
              : status(m)
            : m.adapter
              ? m.adapter === "weather" && m.name !== "Weather Glance"
                ? "Weather Glance"
                : "Folio version"
              : m.image
                ? "Preview"
                : "Example";
          return `<article class="gallery-item ${m.installed ? "installed-module" : ""}"><div class="gallery-preview ${m.installed ? "module-preview" : ""}">${preview ? '<img loading="lazy" src="' + esc(preview) + '" alt="' + esc(m.name) + ' preview">' : '<div class="example"><strong>' + esc(m.name) + "</strong><span></span><span></span><span></span></div>"}</div>
      <div class="card-heading"><h2>${esc(m.name)}</h2>${badge(label)}</div><p>${esc(detail)}</p><div class="row">${action}</div></article>`;
        })
        .join("") || "<p>No matching modules.</p>";
    area.querySelectorAll("img").forEach(
      (img) =>
        (img.onerror = () => {
          img.parentElement.textContent = "Preview unavailable";
        }),
    );
  }
  actions.filterModules = (value, b) => {
    filter = value;
    document
      .querySelectorAll("[data-action=filterModules]")
      .forEach((el) => el.classList.toggle("active", el === b));
    draw();
  };
  let timer;
  $("#filterModules").oninput = (e) => {
    search = e.target.value.trim();
    draw();
    clearTimeout(timer);
    timer = setTimeout(() => fetchCatalogue(search), 350);
  };
  actions.galleryInstall = async (id, button) => {
    const item = [...data.state.extras, ...remote].find((m) => m.id === id);
    if (!item) return;
    if (item.adapter) {
      if (item.adapter === "home") return actions.homeAssistant();
      if (item.adapter === "weather") return weatherSetup(item);
      if (item.adapter === "countdown")
        return nativeSettings(null, {
          native: { key: "countdown" },
          timezone: Intl.DateTimeFormat().resolvedOptions().timeZone,
        });
      button.disabled = true;
      try {
        await installNative(item.adapter, {
          timezone: Intl.DateTimeFormat().resolvedOptions().timeZone,
        });
      } finally {
        button.disabled = false;
      }
      return;
    }
    if (!item.repository) return;
    page(
      "Install " + esc(item.name),
      btn("extensions", "Modules", "arrow-left"),
      '<section class="config"><p>Checking compatibility…</p><p class="error" role="alert"></p></section>',
    );
    try {
      const result = await api("review", { url: item.repository, repo: true });
      reviewImport(result);
    } catch (e) {
      const error = $(".error");
      if (error) error.textContent = e.message;
    }
  };
  async function fetchCatalogue(query) {
    if (!area.isConnected) return;
    $("#catalogNote").textContent = "Loading modules…";
    const results = await Promise.allSettled([
      api("catalog?search=" + encodeURIComponent(query)),
      api("official"),
    ]);
    if (!area.isConnected || query !== search) return;
    const [recipes, official] = results.map((r) => r.value?.items || []);
    const urls = new Set();
    remote = [];
    for (const r of recipes) {
      if (r.repository && urls.has(r.repository)) continue;
      if (r.repository) urls.add(r.repository);
      remote.push({
        ...r,
        id: "recipe-" + r.id,
        description:
          r.adapter || r.repository
            ? r.description
            : "No local version available yet.",
      });
    }
    for (const r of official) {
      if (
        r.native ||
        urls.has(r.url) ||
        (r.adapter && recipes.some((item) => item.adapter === r.adapter))
      )
        continue;
      remote.push({
        ...r,
        id: "official-" + r.name,
        repository: r.adapter ? r.url : null,
        description:
          r.adapter === "weather"
            ? "Local weather forecast."
            : r.adapter
              ? "Latest stories from Hacker News."
              : "Requires a compatible runtime.",
      });
    }
    if (!query) {
      for (const [adapter, name] of [
        ["month", "Simple Calendar"],
        ["weather", "Weather Glance"],
      ]) {
        if (!remote.some((m) => m.adapter === adapter))
          remote.push({
            id: "local-" + adapter,
            name,
            adapter,
            description:
              adapter === "weather"
                ? "Local weather forecast."
                : "Monthly calendar with today highlighted.",
          });
      }
      if (results.every((r) => r.status === "fulfilled")) catalogue = remote;
    }
    $("#catalogNote").textContent = results.some((r) => r.status === "rejected")
      ? "Some modules are temporarily unavailable."
      : "";
    draw();
  }
  draw();
  if (!catalogue) fetchCatalogue("");
  api("gallery-images")
    .then((result) => {
      pictures = result;
      draw();
    })
    .catch(() => {});
  for (const e of installed.filter((e) => sourceOf(e)?.updated))
    getPresets(e.id)
      .then((p) => {
        if (p[0]?.image) thumbs[e.id] = "data:image/png;base64," + p[0].image;
        draw();
      })
      .catch(() => {});
}
async function installNative(key, options) {
  const result = await api("native/" + key, options);
  await load();
  if (location.hash === "#Modules/configure/" + result.id) configure(result.id);
  else actions.connect(result.id);
  notice("Module ready. Choose a screen preset.");
}
function weatherSetup(item, id = null) {
  const src = id ? sourceOf(find("extensions", id))?.native : null;
  page(
    "Weather Glance",
    btn("extensions", "Modules", "arrow-left"),
    `<div class="config-grid"><section><h2>Forecast location</h2><form id="places"><label>Town or city<input name="query" placeholder="e.g. York" maxlength="64" required></label>${submit("Find location")}</form><div id="matches"></div>
  <form id="weatherForm"><h3 id="location">${esc(src?.location || "Choose a location")}</h3>
  ${select("unit", "Temperature", { C: "Celsius", F: "Fahrenheit" }, src?.unit || "C")}
  ${select("period", "Forecast", { daily: "Next seven days", hourly: "Next seven hours" }, src?.period || (item.name.includes("Hourly") ? "hourly" : "daily"))}
  ${submit(id ? "Save changes" : "Install module")}</form><p class="error" role="alert"></p></section>
  <section><h2>${id ? "Screen presets" : "Weather Glance"}</h2>${id ? '<div id="presets"></div>' : item.image ? '<div class="gallery-preview"><img alt="Example forecast" src="/admin/thumbnail/' + esc(item.image) + '"></div>' : ""}<p>Open-Meteo supplies the forecast for your chosen location.</p></section></div>`,
  );
  if (id) perform(() => showPresets(id));
  let chosen = src;
  const form = $("#weatherForm");
  const button = form.querySelector("button");
  button.disabled = !chosen;
  $("#places").onsubmit = async (e) => {
    e.preventDefault();
    const target = $("#matches");
    target.textContent = "Finding locations…";
    try {
      const result = await api(
        "locations?query=" + encodeURIComponent(e.target.elements.query.value),
      );
      target.innerHTML =
        result.items
          .map((place, i) =>
            btn("place", esc(place.location), "monitor", "", i),
          )
          .join("") || "No matches. Try another town.";
      actions.place = (i) => {
        chosen = result.items[i];
        $("#location").textContent = chosen.location;
        target.replaceChildren();
        button.disabled = false;
      };
    } catch (err) {
      target.textContent = err.message;
    }
  };
  form.onsubmit = async (e) => {
    e.preventDefault();
    button.disabled = true;
    try {
      await installNative("weather", {
        ...chosen,
        id,
        unit: form.elements.unit.value,
        period: form.elements.period.value,
      });
    } catch (err) {
      $(".error").textContent = err.message;
      button.disabled = false;
    }
  };
}
actions.homeAssistant = async () => {
  const settings = await api("home");
  page(
    "Home Assistant",
    btn("extensions", "Modules", "arrow-left"),
    `<div class="config-grid"><section><h2>Local connection</h2><form id="haConnect">
    ${input("url", "Home Assistant address", settings.url, "url", "required")}
    ${input("token", "Long-lived access token", "", "password", settings.id ? 'autocomplete="new-password" placeholder="Leave blank to keep the saved token"' : 'required autocomplete="new-password"')}
    ${submit("Load entities")}<p class="error" role="alert"></p></form></section>
    <section id="haSettings"><h2>Dashboard and alerts</h2><p>Connect to choose which devices to show and where to send doorbell alerts.</p></section></div>`,
  );
  const form = $("#haConnect");
  form.onsubmit = async (event) => {
    event.preventDefault();
    const credentials = Object.fromEntries(new FormData(form));
    const button = form.querySelector("button");
    button.disabled = true;
    try {
      const result = await api("home/entities", credentials);
      const entries = result.items;
      const choices = (filter) =>
        Object.fromEntries([
          ["", "Off"],
          ...entries
            .filter((x) => filter.test(x.id))
            .map((x) => [x.id, x.name + " · " + x.id]),
        ]);
      const panel = $("#haSettings");
      panel.innerHTML = `<form id="haConfig"><h2>Dashboard</h2>${input("name", "Dashboard name", find("extensions", settings.id)?.name || "Home Assistant", "text", "required maxlength=64")}
      <label>Find entities<input id="filterEntities" type="search" placeholder="Search by name or ID"></label>
      <div class="ha-entities">${entries.map((x) => `<label class="check"><input type="checkbox" name="entity" value="${esc(x.id)}" ${settings.entities.includes(x.id) ? "checked" : ""}>${esc(x.name)} <small>${esc(x.id)}</small></label>`).join("")}</div>
      <small>Choose up to nine entities.</small><h2>Doorbell alerts</h2>
      ${select("ring", "Ring event", choices(/^event\./), settings.ring)}
      ${select("snapshot", "Snapshot", choices(/^(image|camera)\./), settings.snapshot)}
      ${select("device", "Display", names(data.state.devices), settings.device)}
      <p>Alerts replace one screen at the next check-in. A missing snapshot gives a text alert.</p>
      ${submit(settings.id ? "Save changes" : "Install module")}<p class="error" role="alert"></p></form>`;
      $("#filterEntities").oninput = (e) =>
        panel
          .querySelectorAll(".ha-entities label")
          .forEach(
            (el) =>
              (el.hidden = !el.textContent
                .toLowerCase()
                .includes(e.target.value.toLowerCase())),
          );
      $("#haConfig").onsubmit = async (e) => {
        e.preventDefault();
        const fields = new FormData(e.target);
        const save = e.target.querySelector("button");
        save.disabled = true;
        try {
          const result = await api("home", {
            ...credentials,
            ...Object.fromEntries(fields),
            entities: fields.getAll("entity"),
            timezone: Intl.DateTimeFormat().resolvedOptions().timeZone,
          });
          await load();
          page(
            "Home Assistant",
            btn("extensions", "Modules", "arrow-left") +
              btn("homeAssistant", "Configure", "settings-2"),
            '<section><h2>Screen presets</h2><div id="presets"></div></section>',
          );
          await showPresets(result.id);
        } catch (error) {
          panel.querySelector(".error").textContent = error.message;
          save.disabled = false;
        }
      };
    } catch (error) {
      form.querySelector(".error").textContent = error.message;
    } finally {
      button.disabled = false;
    }
  };
};
function nativeSettings(e, source) {
  const native = source.native;
  if (native.key === "weather") return weatherSetup(e, e.id);
  const calendar = native.key === "month";
  const settings = {
    month: select(
      "week_start",
      "First day of the week",
      { 0: "Monday", 6: "Sunday" },
      String(native.week_start),
    ),
    clock: select(
      "format",
      "Time format",
      { 24: "24-hour", 12: "12-hour" },
      native.format,
    ),
    countdown: input(
      "target",
      "Target date",
      native.target || "",
      "date",
      "required",
    ),
    holidays: select(
      "region",
      "UK region",
      {
        "england-and-wales": "England and Wales",
        scotland: "Scotland",
        "northern-ireland": "Northern Ireland",
      },
      native.region,
    ),
  };
  const zone = ["clock", "month", "countdown"].includes(native.key)
    ? input("timezone", "Timezone", source.timezone, "text", "required")
    : "";
  page(
    esc(e?.name || "Countdown"),
    btn("extensions", "Modules", "arrow-left"),
    `<div class="config-grid"><section><h2>${calendar ? "Calendar settings" : "Module settings"}</h2><form id="nativeSettings">${input("name", native.key === "countdown" ? "Event name" : "Module name", e?.name || "Countdown", "text", "required")}
    ${settings[native.key] || field("Last updated", time(source.updated))}${zone}
    <div class="row">${submit(e ? "Save changes" : "Install module")}${e ? btn("sync", "Refresh now", "refresh-cw") : ""}</div><p class="error" role="alert"></p></form></section><section><h2>Screen presets</h2><div id="presets"></div></section></div>`,
  );
  if (e) perform(() => showPresets(e.id));
  else
    $("#presets").innerHTML = "<p>Choose a date to preview your countdown.</p>";
  actions.sync = async () => {
    await api("refresh/" + source.id, {});
    await reload();
  };
  $("#nativeSettings").onsubmit = (event) => {
    event.preventDefault();
    const values = Object.fromEntries(new FormData(event.target));
    perform(() =>
      installNative(native.key, {
        ...values,
        id: e?.id,
        week_start: Number(values.week_start),
        timezone: values.timezone || source.timezone,
      }),
    );
  };
}
async function getPresets(
  id,
  device = sessionStorage.getItem("display") || data.state.devices[0]?.id || "",
) {
  return (await api("presets/" + id + "?device=" + encodeURIComponent(device)))
    .presets;
}
async function showPresets(id) {
  const panel = $("#presets");
  if (!id) {
    panel.innerHTML = "<p>Save the module to see its screen presets.</p>";
    return;
  }
  const presets = await getPresets(id);
  if (!panel.isConnected) return;
  panel.innerHTML = `<div class="preset-grid">${presets.map(({ layout, image }, i) => `<button class="preset" data-action="preset" data-id="${i}">${image ? `<img src="data:image/png;base64,${image}" alt="">` : '<span class="no-image">Preview available after setup</span>'}<strong>${esc(layout.name)}</strong><small>Open in Designer</small></button>`).join("")}</div>`;
  actions.preset = (i) => open(presets[Number(i)].layout);
  if (presets[0]?.image)
    panel.insertAdjacentHTML(
      "afterbegin",
      `<div class="row preset-actions">${btn("usePreset", "Use on display", "monitor", "primary", id)}</div>`,
    );
}
actions.usePreset = (id) => {
  location.hash =
    "Presets/" +
    (sessionStorage.getItem("display") || data.state.devices[0]?.id || "") +
    "/" +
    id;
};
actions.extensions = () => (location.hash = "Modules");
actions.connect = (id) => (location.hash = "Modules/configure/" + id);
actions.import = () => (location.hash = "Modules/import");
actions.install = (renderer) => {
  const module = data.state.extensions.find(
    (e) => e.manifest.id === "folio." + renderer,
  );
  if (module) actions.connect(module.id);
  else location.hash = "Modules/install/" + renderer;
};
function importModule(name = "") {
  page(
    name ? "Install " + esc(name) : "Import module",
    btn("extensions", "Back", "arrow-left"),
    `<section class="config"><form id="import">${name ? "<p>This listing needs a public repository or a module file. Paste the source to check compatibility.</p>" : ""}<h2>GitHub or GitLab</h2>${input("url", "Repository, folder or manifest URL", "", "url")}<label>Or choose a ZIP or JSON file<input type="file" name="file" accept=".zip,.json"></label>${submit("Inspect package")}<p class="error" role="alert"></p></form></section>`,
  );
  $("#import").onsubmit = async (e) => {
    e.preventDefault();
    const form = new FormData(e.target),
      url = form.get("url");
    try {
      const result = await api(
        "review",
        url
          ? { url, repo: /^https:\/\/(github|gitlab)\.com\//.test(url) }
          : form,
      );
      reviewImport(result);
    } catch (err) {
      $(".error").textContent = err.message;
    }
  };
}
function reviewImport(result) {
  const m = result.manifest;
  page(
    esc(m.name),
    btn("extensions", "Modules", "arrow-left"),
    `<section class="config"><h2>${esc(m.name)}</h2>${field("Author", m.author)}${field("Type", m.recipe ? "Translated list" : m.renderer)}
 ${m.recipe ? field("Public feed", m.recipe.endpoint) + field("Rows", m.recipe.path || "Single record") + field("Columns", m.recipe.columns.join(", ")) + "<p>Folio will fetch this JSON feed hourly and render a native list. Template styles and scripts are excluded.</p>" : field("Fields", Object.keys(m.fields).join(", "))}
 ${btn("confirmImport", "Install module", "plus", "primary")}<div class="error"></div></section>`,
  );
  actions.confirmImport = async () => {
    const button = $('[data-action="confirmImport"]');
    button.disabled = true;
    try {
      const r = await api("install", { ticket: result.ticket, name: m.name });
      await load();
      actions.connect(r.id);
    } catch (e) {
      if (button.isConnected) $(".error").textContent = e.message;
      button.disabled = false;
    }
  };
}
async function photoData(file, size = 960) {
  const img = await createImageBitmap(file),
    canvas = document.createElement("canvas"),
    ratio = Math.min(1, size / Math.max(img.width, img.height));
  canvas.width = Math.round(img.width * ratio);
  canvas.height = Math.round(img.height * ratio);
  canvas.getContext("2d").drawImage(img, 0, 0, canvas.width, canvas.height);
  img.close();
  return canvas.toDataURL("image/jpeg", 0.68).split(",")[1];
}
function configure(id, type) {
  const e = id && find("extensions", id),
    m = e?.manifest || data.state.gallery.find((m) => m.renderer === type);
  if (!m) return extensions();
  const src = e && sourceOf(e),
    renderer = m.renderer;
  if (src?.native?.key === "home") return actions.homeAssistant();
  if (src?.native) return nativeSettings(e, src);
  const inputs = {
    calendar:
      input(
        "url",
        "Local n8n calendar webhook",
        "",
        "password",
        `autocomplete="new-password" placeholder="${src?.kind === "http" ? "Connected · leave blank to keep" : "http://your-server/webhook/…"}"`,
      ) +
      input(
        "timezone",
        "Timezone",
        src?.timezone || Intl.DateTimeFormat().resolvedOptions().timeZone,
      ),
    usage: `<p>Connect the Codex CLI to see your ChatGPT allowance. Only usage figures are sent to Folio.</p><details id="apiOptions" ${src?.kind === "openai" ? "open" : ""}><summary>OpenAI API usage</summary><p>Show the organisation’s API token counts for today. This requires an OpenAI Admin API key and is separate from ChatGPT plan limits.</p>${input("api_key", "Admin API key", "", "password", 'autocomplete="new-password"')}${input("project", "Project ID (optional)", src?.project === "All projects" ? "" : src?.project || "")} ${input("timezone", "Timezone", src?.timezone || Intl.DateTimeFormat().resolvedOptions().timeZone)}</details>`,
    feed:
      input(
        "topic",
        "What news would you like to follow?",
        src?.topic || "",
        "text",
        'required placeholder="e.g. Cycling in Yorkshire"',
      ) + "<small>Google News receives the topic you enter.</small>",
    photos:
      '<label>Choose photos from your iCloud Photos folder<input name="photos" type="file" accept="image/jpeg,image/png" multiple></label><p>Select up to 12 downloaded pictures. Folio rotates the selected copies at each refresh.</p>',
    text: `<label>Message<textarea name="text" required>${esc(src?.initial?.text || "")}</textarea></label>`,
    values: Object.keys(m.fields)
      .map((k) =>
        input(
          k,
          esc(m.id.startsWith("agent.") ? k.replaceAll("_", " ") : k),
          src?.initial?.[k] ?? "",
          m.fields[k] === "number" ? "number" : "text",
          "required",
        ),
      )
      .join(""),
  };
  page(
    esc(e?.name || m.name),
    btn("extensions", "Modules", "arrow-left"),
    `<div class="config-grid"><section><div class="title"><span class="tile">${icon(glyph[renderer])}</span><h2>${esc(m.name)}</h2></div><p>${m.recipe ? "Public GitHub recipe · Native list" : descriptions[renderer]}</p>
<form id="configure">${input("name", "Module name", e?.name || m.name, "text", "required")}${m.recipe ? field("Public feed", m.recipe.endpoint) + field("Columns", m.recipe.columns.join(", ")) : inputs[renderer]}<div class="row">${submit(renderer === "usage" ? "Link Codex account" : id ? "Save changes" : "Add module")}${src && renderer !== "usage" ? btn("sync", "Refresh now", "refresh-cw") : ""}</div><p class="error" role="alert"></p></form></section>
<section class="preset-panel"><h2>Screen presets</h2><div id="presets">Loading previews…</div></section></div>`,
  );
  perform(() => showPresets(id));
  if (renderer === "usage") {
    const options = $("#apiOptions"),
      button = $("#configure button[type=submit]");
    options.ontoggle = () =>
      (button.textContent = options.open
        ? "Connect Usage API"
        : "Link Codex account");
    options.ontoggle();
  }
  if (renderer === "usage" && src) {
    $("#configure").insertAdjacentHTML(
      "beforeend",
      `<div class="row">${badge(status(e))}<small>${src.updated ? "Last update " + time(src.updated) : "Waiting for first update"}</small></div>${btn("resetUsage", "Reset connection", "refresh-cw")}`,
    );
    actions.resetUsage = () =>
      dialog(
        "Reset connection",
        "<p>This revokes the current key and clears the module’s usage data. Link again to issue a new key.</p>" +
          submit("Reset connection"),
        async () => {
          await api("module/" + id + "/reset", {});
          await reload();
          notice("Connection reset.");
        },
      );
  }
  const statusLine = src?.error || "";
  if (statusLine) $(".error").textContent = statusLine;

  actions.sync = async () => {
    try {
      await api("refresh/" + src.id, {});
    } finally {
      await reload();
    }
  };
  $("#configure").onsubmit = async (event) => {
    event.preventDefault();
    const f = new FormData(event.target),
      body = { name: f.get("name") };
    if (renderer === "usage" && $("#apiOptions").open) {
      body.use_api = true;
      body.project = f.get("project");
      body.api_key = f.get("api_key");
      if (!body.api_key && src?.kind !== "openai") {
        $(".error").textContent = "Enter an OpenAI Admin API key.";
        return;
      }
    }
    for (const k of ["url", "timezone", "topic", "text"])
      if (f.has(k)) body[k] = f.get(k);
    try {
      if (renderer === "photos") {
        const files = f.getAll("photos").filter((file) => file.size);
        if (files.length > 12) throw Error("Choose up to 12 photos.");
        body.photos = await Promise.all(files.map(photoData));
      }
      if (renderer === "values")
        body.values = Object.fromEntries(
          Object.entries(m.fields).map(([k, t]) => [
            k,
            t === "number" ? Number(f.get(k)) : f.get(k),
          ]),
        );
      if (!id) id = (await api("module", { renderer })).id;
      const result = await api("module/" + id, body);
      await load();
      if (result.hook) {
        page(
          "Link Codex account",
          btn("extensions", "Done"),
          `<section class="config"><h2>Connect the Codex CLI</h2><p>Download the helper and run it with Python on the computer signed in to Codex. Paste the URL and key when prompted. Keep it running for minute-by-minute updates.</p><a href="/static/codex-link.py" download>Download Codex connector</a><pre>python codex-link.py --once</pre><p>For continuous updates, run python codex-link.py without --once. Use --check to test Codex alone.</p>${input("address", "Connection URL", data.state.base + "/hook/" + result.id, "text", "readonly")}${input("key", "One-time connection key", result.hook, "text", "readonly")}</section>`,
        );
      } else {
        location.hash = "Modules/configure/" + id;
        configure(id);
        notice("Module ready.");
      }
    } catch (err) {
      $(".error").textContent = err.message;
    }
  };
}
function upcoming(d, p) {
  if (!p?.revisions.length) return "";
  const at = d.cursor % p.revisions.length;
  const sequence = [...p.revisions.slice(at), ...p.revisions.slice(0, at)];
  let offset = d.wake;
  return `<div class="upcoming">${sequence
    .map((id, i) => {
      const rev = find("revisions", id);
      const when = offset
        ? new Date(offset * 1000).toLocaleTimeString(undefined, {
            hour: "2-digit",
            minute: "2-digit",
          })
        : "";
      if (offset) offset += d.automatic ? rev.automatic : d.interval;
      const label =
        i === 0 ? (d.pending === "publish" ? "Queued" : "Next") : when;
      return `<button data-action="image" data-id="${id}" title="View ${esc(rev.name)}"><img loading="lazy" src="/admin/image/${id}" alt=""><span><strong>${esc(rev.name)}</strong><small>${label}${!i && when ? " · " + when : ""} · ${(d.automatic ? rev.automatic : d.interval) / 60} min</small></span>${icon("chevron-right")}</button>`;
    })
    .join("")}</div>`;
}
function playlists(display) {
  const active = find("playlists", display?.playlist);
  const cards = data.state.playlists.map((p) => {
    const displays = data.state.devices.filter((d) => d.playlist === p.id);
    const total = displays.length
      ? displays.map((d) => d.name).join(", ")
      : "Unassigned";
    return `<article class="playlist-card"><img loading="lazy" alt="" src="/admin/image/${p.revisions[0]}"><div><h2>${esc(p.name)}</h2><small>${p.revisions.length} ${p.revisions.length === 1 ? "screen" : "screens"} · ${esc(total)}</small></div>${active === p ? badge("Current") : ""}${btn("playlist", "Manage", "settings-2", "", p.id)}</article>`;
  });
  page(
    "Playlists",
    "",
    `<div class="playlist-overview"><section class="playlist-current"><div class="bar"><div><small>Current playlist · ${esc(display?.name || "No display")}</small><h2>${esc(active?.name || "No playlist assigned")}</h2></div><div class="row">${btn("screenChoices", "Add a screen", "plus", "", display?.id)}${active ? btn("playlist", "Edit playlist", "layers", "primary", active.id) : btn("playlist", "Create playlist", "plus", "primary")}</div></div>
  ${active ? `<div class="playlist-stage"><div class="strip"><img alt="Current screen" src="/admin/image/${display.history.find((h) => h.fetched)?.id || display.next_revision || active.revisions[0]}"></div><div><h3>Upcoming screens</h3>${upcoming(display, active)}</div></div>` : "<p>Choose screens for this display in a new playlist.</p>"}</section>
  <div><div class="bar"><h2>All playlists</h2>${btn("playlist", "New playlist", "plus", "primary")}</div><div class="playlist-cards">${cards.join("") || "<p>Start with a new playlist.</p>"}</div></div></div>`,
  );
  $(".playlist-current [data-action=playlist]").dataset.device =
    display?.id || "";
}
actions.myDesigns = () => (location.hash = "Designs");
function designs(display) {
  page(
    "My designs",
    btn("screenChoices", "Choose a screen", "arrow-left", "", display?.id) +
      btn("new", "New screen", "plus", "primary"),
    screenLibrary(),
  );
}
function screenLibrary() {
  const library = data.state;
  return (
    list(
      "Published screens",
      library.screens.map((s) =>
        row(
          "monitor",
          s.name,
          dim(s.layout),
          btn("image", "View", "eye", "", s.current) +
            btn("copyScreen", "Duplicate", "copy", "", s.id) +
            btn("editScreen", "Edit", "", "", s.id),
        ),
      ),
      "Create a screen in Designer.",
    ) +
    (library.designs.length
      ? list(
          "Drafts & templates",
          library.designs.map((s) =>
            row(
              "panels-top-left",
              s.name,
              dim(s.layout),
              btn("design", "Open", "", "", s.id),
            ),
          ),
          "",
        )
      : "")
  );
}
actions.editScreen = (id) => {
  const s = find("screens", id);
  open(s.layout, id, s.current);
};
actions.copyScreen = (id) => {
  const s = find("screens", id);
  open({ ...s.layout, name: (s.name + " copy").slice(0, 64) });
};
actions.design = (id) => open(find("designs", id).layout);
actions.image = (id) =>
  dialog(
    "Rendered image",
    `<div class="preview"><img src="/admin/image/${id}" alt="Published image"></div><div class="row">${btn("actual", "True size", "maximize")}<a href="/admin/image/${id}" download="folio.png">Download PNG</a></div>`,
  );
actions.playlist = (id, button) =>
  (location.hash =
    "Playlists/" + (id || "new") + "/" + (button?.dataset.device || ""));
function playlistEditor(id, device) {
  const p = find("playlists", id),
    entries = p ? [...p.revisions] : [];
  const screens = data.state.screens;
  page(
    p ? "Edit playlist" : "New playlist",
    btn("backPlaylists", "All playlists", "arrow-left"),
    `<div class="playlist-workspace"><section><h2>Screens</h2>${screens.map((s) => `<button class="screen-card" draggable="true" data-action="append" data-id="${s.current}"><img src="/admin/image/${s.current}" alt=""><span>${esc(s.name)}</span>${icon("plus")}</button>`).join("") || "Create a screen in Designer first."}</section>
<section><form id="playlistForm">${input("name", "Playlist name", p?.name || "", "text", p ? "readonly" : "required")}<div id="queue"></div><div id="sequence"></div>
<h3>Displays</h3>${data.state.devices.map((d) => `<label class="check"><input name="device" type="checkbox" value="${d.id}" ${d.playlist === id || d.id === device ? "checked" : ""}>${esc(d.name)}</label>`).join("")}
${submit("Save playlist")}<div class="error" role="alert"></div></form></section></div>`,
  );
  function renderQueue() {
    const target = $("#queue");
    target.innerHTML =
      entries
        .map(
          (rev, i) =>
            `<div class="record" draggable="true" data-position="${i}">${icon("grip-vertical")}<img src="/admin/image/${rev}" alt=""><strong>${esc(find("revisions", rev)?.name || "Earlier revision")}</strong><div class="reorder">${btn("up", "Up", "", "", i)}${btn("down", "Down", "", "", i)}${btn("del", "Remove", "", "", i)}</div></div>`,
        )
        .join("") || "<p>Drag screens here or click a screen to add it.</p>";
    const preview = entries.map((rev) => find("revisions", rev));
    const devices = Array.from(
      $("#playlistForm").querySelectorAll('[name="device"]:checked'),
      (el) => find("devices", el.value),
    );
    $("#sequence").innerHTML = entries.length
      ? `<strong>${preview.map((r) => esc(r.name)).join(" → ")}</strong>${(devices.length
          ? devices
          : [null]
        )
          .map((d) => {
            const seconds = preview.reduce(
              (sum, r) => sum + (d && !d.automatic ? d.interval : r.automatic),
              0,
            );
            return field(
              d?.name || "Automatic refresh",
              seconds / 60 + " min per cycle",
            );
          })
          .join("")}`
      : "";
    target
      .querySelectorAll("[draggable]")
      .forEach(
        (el) =>
          (el.ondragstart = (e) =>
            e.dataTransfer.setData(
              "text/plain",
              "move:" + el.dataset.position,
            )),
      );
  }
  document
    .querySelectorAll(".screen-card")
    .forEach(
      (el) =>
        (el.ondragstart = (e) =>
          e.dataTransfer.setData("text/plain", el.dataset.id)),
    );
  $("#playlistForm").onchange = renderQueue;
  const queue = $("#queue");
  queue.ondragover = (e) => {
    e.preventDefault();
    queue.classList.add("over");
  };
  queue.ondragleave = () => queue.classList.remove("over");
  queue.ondrop = (e) => {
    e.preventDefault();
    queue.classList.remove("over");
    const value = e.dataTransfer.getData("text/plain"),
      origin = e.target.closest("[data-position]");
    let position = origin ? Number(origin.dataset.position) : entries.length;
    if (value.startsWith("move:")) {
      const from = Number(value.slice(5));
      if (!Number.isInteger(from) || from < 0 || from >= entries.length) return;
      entries.splice(position, 0, ...entries.splice(from, 1));
    } else if (screens.some((s) => s.current === value))
      entries.splice(position, 0, value);
    renderQueue();
  };
  actions.append = (rev) => {
    entries.push(rev);
    renderQueue();
  };
  actions.del = (i) => {
    entries.splice(Number(i), 1);
    renderQueue();
  };
  actions.up = (i) => {
    if (Number(i) > 0) entries.splice(i - 1, 0, ...entries.splice(i, 1));
    renderQueue();
  };
  actions.down = (i) => {
    if (Number(i) < entries.length - 1)
      entries.splice(Number(i) + 1, 0, ...entries.splice(i, 1));
    renderQueue();
  };
  $("#playlistForm").onsubmit = async (event) => {
    event.preventDefault();
    const form = new FormData(event.target);
    try {
      if (!entries.length) throw Error("Add at least one screen.");
      await api("playlist", {
        name: form.get("name"),
        revisions: entries,
        devices: form.getAll("device"),
      });
      await load();
      actions.backPlaylists();
      notice("Playlist saved.");
    } catch (err) {
      $(".error").textContent = err.message;
    }
  };
  renderQueue();
}
actions.backPlaylists = () => (location.hash = "Playlists");
function displays() {
  page(
    "Displays",
    data.state.admin ? btn("device", "Add display", "plus", "primary") : "",
    list(
      "Registered displays",
      data.state.devices.map((d) =>
        row(
          "monitor",
          d.name,
          d.model + " · " + dim(d) + " · " + time(d.seen),
          badge(d.online ? "Online" : "Offline") +
            btn("detail", "Details", "chevron-right", "", d.id),
        ),
      ),
      "Register a MAC address to pair a display.",
    ),
  );
}
actions.detail = (id) => (location.hash = "Home/" + id);
actions.device = () =>
  dialog(
    "Add display",
    input("name", "Name", "", "text", "required") +
      input("model", "Model", "TRMNL OG") +
      input(
        "mac",
        "MAC address",
        "",
        "text",
        'required placeholder="AA:BB:CC:DD:EE:FF"',
      ) +
      `<div class="pair">${input("width", "Width", 800, "number")}${input("height", "Height", 480, "number")}</div>` +
      input(
        "interval",
        "Refresh interval (seconds)",
        900,
        "number",
        "min=60 max=86400",
      ) +
      submit("Register display"),
    async () => {
      const f = form();
      const result = await api("device", {
        ...f,
        width: Number(f.width),
        height: Number(f.height),
        interval: Number(f.interval),
      });
      await load();
      modal.close();
      actions.detail(result.id);
    },
  );
function readyModules() {
  return data.state.extensions.filter(
    (e) => sourceOf(e)?.updated && !sourceOf(e)?.error,
  );
}
async function availablePresets(modules, device) {
  const results = await Promise.allSettled(
    modules.map((e) => getPresets(e.id, device?.id)),
  );
  return results.flatMap((r, i) =>
    r.status === "fulfilled"
      ? r.value
          .filter((p) => p.image)
          .map((p) => ({ ...p, key: modules[i].id + ":" + p.layout.name }))
      : [],
  );
}
function homePresets(d) {
  const panel = $("#homePresets");
  const modules = readyModules();
  if (!modules.length) {
    panel.innerHTML = data.state.admin
      ? btn("extensions", "Set up a module", "blocks")
      : "No modules ready yet.";
    return;
  }
  availablePresets(modules, d).then((choices) => {
    if (!panel.isConnected) return;
    const favorite = (p) => data.state.favorites.includes(p.key);
    const picks = choices.filter(favorite);
    for (const m of modules) {
      const next = choices.find((p) => p.layout.modules[0].extension === m.id);
      if (next && !picks.some((p) => p.layout.modules[0].extension === m.id))
        picks.push(next);
    }
    for (const p of choices) if (!picks.includes(p)) picks.push(p);
    panel.innerHTML =
      picks
        .slice(0, 4)
        .map(
          (p) =>
            `<button class="home-preset" data-action="homePreset" data-id="${esc(p.key)}"><img alt="" src="data:image/png;base64,${p.image}"><span>${favorite(p) ? "★ " : ""}${esc(p.layout.name)}</span></button>`,
        )
        .join("") || "No previews available.";
    actions.homePreset = (key) => {
      location.hash =
        "Presets/" + (d?.id || "") + "/" + encodeURIComponent(key);
    };
  });
}
function home(d) {
  if (d) sessionStorage.setItem("display", d.id);
  const playlist = find("playlists", d?.playlist),
    delivered = d?.history.find((h) => h.fetched),
    assigned = d?.revision || playlist?.revisions[0];
  const screen =
    find("revisions", delivered?.revision || assigned) ||
    (!d ? data.state.screens[0] : null);
  const image = delivered?.id || assigned || screen?.current;
  const queuedImage = d?.queued_frame || d?.next_revision;
  const queue =
    d?.pending && (!playlist || d.queued_frame)
      ? `<div class="next-frame">${queuedImage ? `<button type="button" class="queued-preview" data-action="image" data-id="${queuedImage}" aria-label="View queued image"><img src="/admin/image/${queuedImage}" alt="Queued preview"></button>` : ""}<div><small>Queued for next check-in</small><strong>${esc(find("revisions", d.next_revision)?.name || d.history.find((h) => h.id === d.queued_frame)?.detail || (d.pending === "test" ? "Test pattern" : "Refresh display"))}</strong></div></div>`
      : "";
  const wake = d?.wake
    ? d.wake * 1000 < Date.now()
      ? "Due now"
      : time(d.wake)
    : "Waiting for check-in";
  const edit = screen
    ? btn(
        "screenChoices",
        "Change screen",
        "panels-top-left",
        "primary edit-screen",
        d?.id,
      )
    : btn("screenChoices", "New screen", "plus", "primary edit-screen", d?.id);
  const control = btn(
    "playlist",
    playlist ? "Edit playlist" : "New playlist",
    "layers",
    "",
    playlist?.id,
  );
  const preview = image
    ? `<img src="/admin/image/${image}" alt="Display image">`
    : `<div class="empty-home"><h2>${d ? "Waiting for a screen" : "Welcome to Folio"}</h2><p>${d ? "Choose a playlist or design a screen." : "Add a display or start with Designer."}</p></div>`;
  page(
    d ? esc(d.name) : "Home",
    btn("displays", "Displays", "monitor") +
      (data.state.admin ? btn("device", "Add display", "plus") : "") +
      (d ? btn("advanced", "Configure", "settings-2", "", d.id) : "") +
      btn("reload", "Reload", "refresh-cw"),
    `<div class="home-grid"><section class="home-panel"><div class="bar"><div><small>${delivered ? "Downloaded · " + time(delivered.fetched) : image ? "Published preview · awaiting check-in" : "No image yet"}</small><h2>${esc(screen?.name || delivered?.detail || "Display preview")}</h2></div>${edit}</div><div class="home-image">${preview}</div>${queue}</section>
    <div class="home-side"><section class="home-upcoming"><div class="bar"><div><small>${playlist ? "Upcoming screens" : "Playlist"}</small><h2>${esc(playlist?.name || "Unassigned")}</h2></div>${control}</div>
    ${playlist ? upcoming(d, playlist) : "<p>Create a playlist to rotate screens automatically.</p>"}
    ${playlist ? btn("screenChoices", "Add a screen", "plus", "", d.id) : ""}</section>
    ${
      d
        ? `<section class="home-settings"><div class="bar"><h2>Display ${badge(d.online ? "Online" : "Offline")}</h2></div>
    ${field("Battery", batteryLabel(d))}${field("Expected wake", wake)}${field("Signal", d.rssi != null ? d.rssi + " dBm" : "—")}
    ${field("Last check-in", time(d.seen))}
    ${d.history[0]?.status === "error" ? `<p class="warning">${esc(d.result)}</p>` : ""}</section>`
        : ""
    }
    ${
      d && data.state.admin
        ? `<section class="refresh-panel"><div><h2>Refresh interval · ${d.effective / 60} min</h2><small>${d.refresh_queued ? "Fresh image ready for the next check-in." : "Timing changes apply when the display wakes."}</small></div>
    <form id="refreshTime">${select("rate", "Update every", { auto: "Automatic", 1: "1 minute", 5: "5 minutes", 10: "10 minutes", 15: "15 minutes", 20: "20 minutes", 30: "30 minutes", 60: "1 hour", custom: "Custom" }, d.automatic ? "auto" : [1, 5, 10, 15, 20, 30, 60].includes(d.interval / 60) ? String(d.interval / 60) : "custom")}
    <div id="customTime" hidden>${input("minutes", "Minutes", d.interval / 60, "number", 'min="1" max="1440" required')}</div>
    ${submit("Change time")}</form>
    <button type="button" id="refreshNow" class="primary" title="Prepare an image now for the next device check-in" ${(d.pending && d.pending !== "publish") || (!playlist && !d.revision) ? "disabled" : ""}>${icon("refresh-cw")}Refresh now</button>
    <div class="error" role="alert"></div></section>`
        : ""
    }
    </div><section class="home-presets"><div class="bar"><h2>Screen presets</h2><div class="row">${data.state.admin ? btn("extensions", "Module library", "blocks", "plain") : ""}${btn("screenChoices", "All presets", "layers", "", d?.id)}</div></div><div id="homePresets"></div></section></div>`,
  );
  main.classList.add("dashboard");
  homePresets(d);
  if ($("#refreshTime")) refreshControls(d);
  $('[data-action="playlist"]').dataset.device = d?.id || "";
  homeTimer = setTimeout(() => {
    if (
      !modal.open &&
      !$("#refreshTime:focus-within") &&
      !$("#refreshNow[aria-busy=true]")
    )
      perform(reload);
  }, 30000);
}
function refreshControls(d) {
  const form = $("#refreshTime");
  const custom = $("#customTime");
  const button = $("#refreshNow");
  const toggle = () => {
    custom.hidden = form.elements.rate.value !== "custom";
    form.elements.minutes.disabled = custom.hidden;
  };
  form.elements.rate.onchange = toggle;
  toggle();
  form.onsubmit = (event) => {
    event.preventDefault();
    perform(async () => {
      const rate = form.elements.rate.value;
      const interval =
        rate === "auto"
          ? d.interval
          : 60 * Number(rate === "custom" ? form.elements.minutes.value : rate);
      await api("device/" + d.id + "/settings", {
        name: d.name,
        automatic: rate === "auto",
        interval,
      });
      await reload();
      notice("Interval saved. It takes effect at the next check-in.");
    });
  };
  button.onclick = async () => {
    button.disabled = true;
    button.setAttribute("aria-busy", "true");
    button.textContent = "Preparing image…";
    try {
      await api("device/" + d.id, { action: "refresh" });
      await reload();
      notice("Fresh image queued. Press the rear button to wake the display.");
    } catch (error) {
      $(".refresh-panel .error").textContent = error.message;
      button.removeAttribute("aria-busy");
      button.innerHTML = icon("refresh-cw") + "Refresh now";
      button.disabled = false;
    }
  };
}
function displaySettings(d) {
  const settings = $("#displaySettings");
  if (!settings) return;
  const toggle = () =>
    (settings.elements.interval.disabled = settings.elements.automatic.checked);
  settings.elements.automatic.onchange = toggle;
  toggle();
  settings.onsubmit = (event) => {
    event.preventDefault();
    perform(async () => {
      await api("device/" + d.id + "/settings", {
        name: settings.elements.name.value,
        automatic: settings.elements.automatic.checked,
        interval: Number(settings.elements.interval.value) * 60,
      });
      await reload();
      notice("Display settings saved.");
    });
  };
}
actions.advanced = (id) => (location.hash = "Home/details/" + id);
actions.screenChoices = (id) => (location.hash = "Presets/" + id);
async function screenChoices(device, focusModule) {
  const playlist = find("playlists", device?.playlist);
  const current =
    data.state.screens.find(
      (s) =>
        s.current ===
        (device?.history.find((h) => h.fetched)?.revision ||
          device?.revision ||
          playlist?.revisions[0]),
    ) || (!device ? data.state.screens[0] : null);
  page(
    "Choose a screen",
    btn("backHome", "Home", "arrow-left", "", device?.id) +
      (current
        ? btn(
            "editScreen",
            "Open Designer",
            "panels-top-left",
            "primary",
            current.id,
          )
        : btn("new", "Open Designer", "panels-top-left", "primary")),
    `<div class="bar"><h2>Screen presets</h2>${btn("myDesigns", "My designs", "layers")}</div>
    <div id="choices" class="choice-grid">Loading screens…</div>
    <section class="quick-build"><h2>Build a screen</h2><div class="quick-options">${["Full screen", "Vertical split", "Horizontal split", "2 × 2 grid"].map((key, i) => `<button data-action="quick" data-id="${key}"><span class="mini-layout layout-${i}">${"<i></i>".repeat([1, 2, 2, 4][i])}</span>${["Single module", "Split screen", "Stacked", "Four panels"][i]}</button>`).join("")}</div>
    <div id="builder"></div></section>`,
  );
  const panel = $("#choices");
  const modules = readyModules();
  actions.quick = (key) => {
    const slots = {
      "Full screen": ["Full screen"],
      "Vertical split": ["Left", "Right"],
      "Horizontal split": ["Top", "Bottom"],
      "2 × 2 grid": ["Top left", "Top right", "Bottom left", "Bottom right"],
    }[key];
    const container = $("#builder");
    if (!modules.length) {
      container.innerHTML = "<p>Set up a module first.</p>";
      return;
    }
    container.innerHTML = `<form class="quick-form">${slots.map((label, i) => select("slot" + i, label, Object.fromEntries(modules.map((m) => [m.id, m.name])), modules[i % modules.length].id)).join("")}${submit("Preview screen")}</form>`;
    document
      .querySelectorAll(".quick-options button")
      .forEach((b) => b.classList.toggle("active", b.dataset.id === key));
    container.querySelector("form").onsubmit = (e) => {
      e.preventDefault();
      const ids = Array.from(
        e.target.querySelectorAll("select"),
        (s) => s.value,
      );
      perform(() => previewChoice({ layout: quickLayout(key, device, ids) }));
    };
    container.scrollIntoView({ block: "nearest" });
  };
  const choices = await availablePresets(modules, device);
  if (!panel.isConnected) return;
  const pinned = (key) => data.state.favorites.includes(key);
  function show() {
    const ordered = choices
      .slice()
      .sort((a, b) => Number(pinned(b.key)) - Number(pinned(a.key)));
    panel.innerHTML =
      ordered
        .map(
          (p) =>
            `<article class="choice"><button class="choice-image" data-action="choose" data-id="${esc(p.key)}"><img alt="" src="data:image/png;base64,${p.image}"><strong>${esc(p.layout.name)}</strong></button><div class="row">${btn("favorite", pinned(p.key) ? "★ Saved" : "☆ Favorite", "", "plain", p.key)}${btn("choose", "Add", "plus", "", p.key)}</div></article>`,
        )
        .join("") ||
      "<p>Configure a module to get started with screen presets.</p>";
  }
  actions.favorite = async (key) => {
    const favorite = !pinned(key);
    await api("favorites", { preset: key, favorite });
    data.state.favorites = data.state.favorites.filter((k) => k !== key);
    if (favorite) data.state.favorites.push(key);
    show();
  };
  actions.choose = (key) => previewChoice(choices.find((p) => p.key === key));
  async function previewChoice(choice) {
    const result = await api("preview", choice.layout);
    const affected = playlist?.displays.map((id) => find("devices", id)?.name);
    const canApply =
      device && !result.invalid && (!playlist || affected.every(Boolean));
    const older = playlist?.revisions.includes(
      device?.history.find((h) => h.fetched)?.revision,
    );
    const replace = older
      ? device.history.find((h) => h.fetched).revision
      : device?.next_revision;
    const options = playlist?.revisions
      .map((id, i) =>
        option(id, i + 1 + ". " + find("revisions", id)?.name, replace),
      )
      .join("");
    page(
      esc(choice.layout.name),
      btn("allPresets", "All presets", "arrow-left") +
        btn("customize", "Open Designer", "panels-top-left"),
      `<section class="screen-choice"><div class="preview"><img alt="Screen preview" src="data:image/png;base64,${result.image}"></div>
      ${result.warnings.map((w) => `<p class="warning">${esc(w.message)}</p>`).join("")}
      ${
        canApply
          ? `<div class="assignment">${field("Display", device.name)}${field("Playlist", playlist?.name || "Direct assignment")}
      ${affected?.length > 1 ? '<p class="warning">This change affects every display using this playlist. ' + esc(affected.join(", ")) + "</p>" : ""}
      ${playlist ? `<label>Screen to replace<select id="replace">${options}</select></label>` : field("Replace", find("revisions", device.revision)?.name || "Empty display")}
      <div class="row">${result.warnings.length ? '<label class="check"><input id="acceptWarnings" type="checkbox">Accept warnings</label>' : ""}${btn("applyPreset", playlist ? "Replace this screen" : "Show on display", "send", "primary", "replace")}${playlist ? btn("applyPreset", "Add to playlist", "plus", "", "append") : device.revision ? btn("applyPreset", "Create playlist", "plus", "", "append") : ""}</div>${!playlist && device.revision ? '<div id="newList" hidden>' + input("newPlaylist", "Playlist name", device.name.slice(0, 50) + " playlist") + "<p>Keep the current screen and add this one.</p>" + btn("applyPreset", "Create and add", "plus", "primary", "create") + "</div>" : ""}</div>`
          : device && !result.invalid
            ? "<p>Ask an administrator to edit this shared playlist.</p>"
            : ""
      }</section>`,
    );
    actions.allPresets = () => screenChoices(device);
    actions.customize = () => open(choice.layout);
    actions.applyPreset = async (action) => {
      if (action === "append" && !playlist) {
        $("#newList").hidden = false;
        $('[name="newPlaylist"]').focus();
        return;
      }
      if ($("#acceptWarnings") && !$("#acceptWarnings").checked)
        throw Error("Review the warnings before publishing.");
      await api("publish", {
        ticket: result.ticket,
        playlist: playlist?.name || "",
        devices: [device.id],
        target: {
          device: device.id,
          playlist: device.playlist,
          revision: device.revision,
          entries: playlist?.revisions || [],
          displays: playlist?.displays || [],
        },
        replace: action === "replace" && playlist ? $("#replace").value : null,
        new_playlist:
          action === "create" ? $("[name=newPlaylist]").value : null,
        acknowledge: !!$("#acceptWarnings")?.checked,
      });
      await load();
      actions.detail(device.id);
      notice("Screen queued for the next check-in.");
    };
  }
  show();
  if (focusModule) {
    const choice = choices.find(
      (c) =>
        c.layout.modules[0].extension === focusModule ||
        encodeURIComponent(c.key) === focusModule,
    );
    if (choice) await previewChoice(choice);
  }
}
actions.agent = () => (location.hash = "Agent/screens");
actions.developModule = () => (location.hash = "Agent/modules");
actions.backDesigner = () => (location.hash = "Designer");
actions.account = () => (location.hash = "Account");
function account() {
  const config = data.state.oidc;
  const link = config?.linked
    ? btn("unlink", "Unlink Authentik")
    : config
      ? location.origin === config.site
        ? btn("link", "Link Authentik", "log-in")
        : `<a href="${esc(config.site)}">Open Folio over HTTPS to link</a>`
      : "";
  const photo = localStorage.getItem("folio-portrait");
  page(
    "Account",
    btn("backHome", "Back to display", "arrow-left"),
    `<div class="account-grid">
    <section class="profile-editor"><div class="bar"><h2>Login photo</h2>${photo ? btn("clearPhoto", "Remove photo", "trash-2", "plain") : ""}</div>
    <div class="photo-picker"><input type="file" name="avatar" id="avatar" accept="image/jpeg,image/png,image/webp" hidden>
    <label for="avatar"><span class="portrait">${photo ? '<img src="' + esc(photo) + '" alt="Current photo">' : "P"}</span><strong>Choose a photo</strong><small>or drop a JPG, PNG or WebP here</small></label></div>
    <div class="bar"><small>Saved on this browser</small><button id="savePortrait" class="primary" disabled>Save photo</button></div><div class="error" role="alert"></div></section>
    <section class="account-signin"><h2>Sign-in methods</h2>
    <div class="record"><span class="tile">${icon("settings-2")}</span><div class="info"><strong>Manual credentials</strong><small>${esc(data.state.username || (data.state.admin ? "admin" : "Editor"))}</small></div>${badge("Ready")}</div>
    <div class="record"><span class="tile">${icon("blocks")}</span><div class="info"><strong>Authentik</strong><small>${config?.linked ? "Connected" : config ? "Ready to link" : "Setup required"}</small></div></div>
    ${link || (data.state.admin ? btn("provider", "Configure Authentik", "settings-2") : "<p>Ask your administrator to configure Authentik.</p>")}
    <hr>${btn("logout", "Sign out", "log-out", "plain")}</section></div>`,
  );
  const picker = $(".photo-picker");
  let pending = null;
  async function choose(file) {
    if (!file) return;
    try {
      if (
        !["image/jpeg", "image/png", "image/webp"].includes(file.type) ||
        file.size > 12000000
      )
        throw Error("Choose a JPG, PNG or WebP up to 12 MB.");
      pending = "data:image/jpeg;base64," + (await photoData(file, 256));
      if (!picker.isConnected) return;
      picker.querySelector(".portrait").innerHTML =
        '<img src="' + pending + '" alt="New photo preview">';
      $(".error").textContent = "";
      $("#savePortrait").disabled = false;
    } catch (err) {
      $(".error").textContent = err.message;
    }
  }
  $("#avatar").onchange = (e) => choose(e.target.files[0]);
  picker.ondragover = (e) => {
    e.preventDefault();
    picker.classList.add("over");
  };
  picker.ondragleave = () => picker.classList.remove("over");
  picker.ondrop = (e) => {
    e.preventDefault();
    picker.classList.remove("over");
    choose(e.dataTransfer.files[0]);
  };
  $("#savePortrait").onclick = () => {
    localStorage.setItem("folio-portrait", pending);
    account();
    notice("Login photo saved.");
  };
}
actions.clearPhoto = () => {
  localStorage.removeItem("folio-portrait");
  account();
};
actions.link = () => connectIdentity(true);
actions.unlink = async () => {
  await api("oidc/unlink", {});
  await reload();
};
actions.provider = () => {
  const config = data.state.oidc;
  dialog(
    "Authentik · OpenID Connect",
    `<p>Use a confidential provider with a signing key, the openid scope and a strict redirect URI. Add the callback address below to the provider.</p>
  ${input("site", "Folio HTTPS address", config?.site || "", "url", 'required placeholder="https://folio.example.com"')}
  <div id="callback"></div>
  ${input("issuer", "Issuer URL", config?.issuer || "", "url", 'required placeholder="https://auth.example.com/application/o/folio/"')}
  ${input("client_id", "Client ID", config?.client_id || "", "text", "required")}
  ${input("secret", "Client secret", "", "password", 'required autocomplete="off"')}
  ${submit("Save and check discovery")}`,
    async () => {
      await api("oidc", form());
      await reload();
      notice("Provider saved. Link your account from Account.");
    },
  );
  const site = $('[name="site"]');
  const update = () =>
    ($("#callback").textContent =
      (site.value.replace(/\/$/, "") || "https://folio.example.com") +
      "/auth/callback");
  site.oninput = update;
  update();
};
const grants = (user) =>
  data.state.devices
    .map(
      (d) =>
        `<label class="check"><input name="device" type="checkbox" value="${d.id}" ${user && (!user.restricted || user.devices.includes(d.id)) ? "checked" : ""}>${esc(d.name)}</label>`,
    )
    .join("") || "Add a display first.";
const assigned = () => new FormData($("dialog form")).getAll("device");
actions.grant = (id) =>
  dialog(
    "Display access",
    `<p>Choose the displays ${esc(find("users", id).username)} can manage.</p>${grants(find("users", id))}${submit("Save access")}`,
    async () => {
      await api("users/" + id, { devices: assigned() });
      await reload();
    },
  );
function admin() {
  const s = data.state,
    info = s.update;
  const metrics = [
    [
      "Displays",
      s.devices.filter((d) => d.online).length + " / " + s.devices.length,
      "Online",
      "monitor",
      "displays",
    ],
    ["Modules", s.extensions.length, "Installed", "blocks", "extensions"],
    ["Playlists", s.playlists.length, "Saved", "layers", "backPlaylists"],
    [
      "Accounts",
      s.users.length + 1,
      "Including admin",
      "settings-2",
      "accounts",
    ],
  ];
  const issues = s.extensions.filter((e) => sourceOf(e)?.error);
  const accounts = s.users.map((u) =>
    row(
      "settings-2",
      u.username,
      "Full access",
      btn("resetUser", "Reset password", "", "", u.id) +
        btn("removeUser", "Remove", "", "", u.id),
    ),
  );
  page(
    "Admin",
    btn("reload", "Refresh", "refresh-cw"),
    `<div class="metrics">${metrics.map(([name, count, detail, glyph, action]) => `<button data-action="${action}"><span class="tile">${icon(glyph)}</span><span><small>${name}</small><strong>${count}</strong></span><small>${detail}</small></button>`).join("")}</div>
  <div class="admin-grid"><div class="admin-main"><section id="accounts"><div class="bar"><h2>Accounts</h2>${btn("user", "Add user", "plus", "primary")}</div>
  ${row("settings-2", "admin", "Administrator · All displays", btn("account", "Account settings"))}${accounts.join("")}</section>
  <section><div class="bar"><h2>Device activity</h2>${btn("displays", "All displays", "monitor", "plain")}</div>
  ${s.devices.map((d) => row("monitor", d.name, "Last download · " + time(d.history.find((h) => h.fetched)?.fetched), badge(d.online ? "Online" : "Offline") + btn("advanced", "Details", "", "", d.id))).join("") || "<p>No displays connected.</p>"}
  ${issues.map((e) => row("circle-alert", e.name, "Needs attention", btn("connect", "Configure", "", "", e.id))).join("")}</section></div>
  <div class="admin-side"><section><h2>Sign-in</h2>${field("Manual credentials", "Enabled")}${field("Authentik", s.oidc ? "Configured" : "Not configured")}${btn("provider", "Configure Authentik", "settings-2")}</section>
  <section><div class="bar"><h2>Folio updates</h2>${btn("updateConfig", "Configure", "settings-2", "plain")}</div>${field("Repository", info.repo || "Not configured")}${field("Branch", info.branch || "main")}${field("Status", info.status)}<div class="row">${btn("update", "Update", "refresh-cw", "primary")}${btn("reload", "Check status")}</div></section>
  <section><h2>Server</h2>${field("Address", s.base)}${field("Published screens", s.screens.length)}</section>${s.user === "admin" ? `<section><h2>Private feedback</h2><p>Messages stay on this server.</p>${btn("viewFeedback", "View feedback", "eye")}</section>` : ""}</div></div>`,
  );
}
actions.accounts = () => $("#accounts").scrollIntoView({ block: "start" });
actions.user = () =>
  dialog(
    "Add user",
    input("username", "Username", "", "text", "required") +
      input(
        "password",
        "Password",
        "",
        "password",
        'minlength="12" required autocomplete="new-password"',
      ) +
      submit("Add user"),
    async () => {
      const { username, password } = form();
      await api("users", { username, password, devices: [] });
      await reload();
    },
  );
actions.resetUser = (id) =>
  dialog(
    "Reset password",
    input(
      "password",
      "New password",
      "",
      "password",
      'required minlength="12" autocomplete="new-password"',
    ) + submit("Reset password"),
    async () => {
      await api("users/" + id, form());
      await reload();
    },
  );
actions.removeUser = (id) =>
  dialog(
    "Remove user",
    `<p>Remove access for ${esc(find("users", id).username)}?</p>` +
      submit("Remove user"),
    async () => {
      await api("users/" + id, { remove: true });
      await reload();
    },
  );
actions.updateConfig = () =>
  dialog(
    "GitHub repository",
    input(
      "repo",
      "Public GitHub URL",
      data.state.update.repo,
      "url",
      "required",
    ) +
      input(
        "branch",
        "Branch",
        data.state.update.branch || "main",
        "text",
        "required",
      ) +
      "<p>Use a repository you control. Updates build and run its code on this server.</p>" +
      submit("Save repository"),
    async () => {
      await api("update/config", form());
      await reload();
    },
  );
actions.update = () => {
  if (!data.state.update.repo) return actions.updateConfig();
  dialog(
    "Update Folio",
    `<p>Pull ${esc(data.state.update.branch)} from ${esc(data.state.update.repo)} and restart Folio?</p>` +
      submit("Update"),
    async () => {
      await api("update", {});
      modal.close();
      notice("Update requested. Check status after the restart.");
      await load();
      route();
    },
  );
};
function detail(id) {
  const d = find("devices", id),
    p = find("playlists", d.playlist),
    last = d.history.find((h) => h.bytes);
  const name = (rev) => find("revisions", rev)?.name || "Earlier revision";
  const command = (label, action) => btn("command", label, "", "", action);
  page(
    esc(d.name),
    btn("backHome", "Display home", "arrow-left", "", id) +
      btn("reload", "Reload", "refresh-cw"),
    `${data.state.admin ? `<section class="device-preferences"><h2>Display settings</h2><form id="displaySettings">${input("name", "Display name", d.name, "text", "required")}<label class="check"><input name="automatic" type="checkbox" ${d.automatic ? "checked" : ""}>Automatic refresh</label>${input("interval", "Manual interval (minutes)", d.interval / 60, "number", 'min="1" max="1440" required')}${submit("Save settings")}</form></section>` : ""}<div class="details"><section><h2>Connection ${badge(d.online ? "Online" : "Offline")}</h2>${field("Model", d.model + " · " + dim(d))}${field("MAC", d.mac)}${field("Firmware", d.firmware)}${field("Check-in", time(d.seen))}${field("Wi-Fi", d.rssi != null ? d.rssi + " dBm" : null)}${field("Battery", batteryLabel(d))}${field("Charging", d.charging == null ? null : d.charging ? "Yes" : "No")}
${field("Pairing", d.pairing * 1000 > Date.now() ? "Open until " + time(d.pairing) : d.paired ? "Paired" : "Closed")}
<p>Set the device server URL to <strong>${esc(data.state.base)}</strong> during setup.</p>${data.state.admin ? command("Pair again", "pair") : ""}</section>
<section><h2>Delivery</h2>${field("Assignment", p?.name || (d.revision ? name(d.revision) : "Unassigned"))}${field("Last screen", last?.revision ? name(last.revision) : "—")}${field("Interval", d.effective + " s")}${field("Last render", time(last?.created))}${field("Downloaded", time(last?.fetched))}${field("Result", d.result)}${field("Expected wake", d.wake ? (d.wake * 1000 < Date.now() ? "Due now" : time(d.wake)) : "Waiting for check-in")}${field("Queued", d.pending ? (d.next_revision ? name(d.next_revision) : d.pending) : "—")}
<div class="row">${data.state.admin ? command("Refresh now", "refresh") : ""}${data.state.admin ? command("Retry failed render", "retry") + command("Force update", "force") + command("Test image", "test") : ""}</div><p>Actions run when the device wakes.</p></section></div>
${list(
  "Render history & device logs",
  d.history.map((h) =>
    row(
      h.status === "error" ? "circle-alert" : "activity",
      h.detail,
      time(h.created) +
        (h.bytes ? ` · ${h.duration} ms · ${h.bytes} bytes` : ""),
      h.bytes
        ? btn("image", "View", "eye", "", h.id) +
            (h.revision && data.state.admin
              ? btn("rollback", "Roll back", "", "", h.id)
              : "")
        : "",
    ),
  ),
  "Waiting for the first check-in.",
)}`,
  );
  displaySettings(d);
  actions.command = async (action) => {
    await api("device/" + id, { action });
    await reload();
    notice(
      action === "pair"
        ? "Pairing open for ten minutes."
        : action === "refresh"
          ? "Fresh image ready for the next check-in."
          : "Queued for next check-in.",
    );
  };
  actions.rollback = (frame) =>
    dialog(
      "Roll back",
      `<p>Restore this image at the next check-in and switch to its screen revision.</p>${submit("Roll back")}`,
      async () => {
        await api("device/" + id, { action: "rollback", frame });
        await reload();
      },
    );
}
actions.backHome = (id) => (location.hash = id ? "Home/" + id : "Home");
actions.feedback = () => dialog("Send feedback", '<label>Your feedback<textarea name="message" maxlength="4000" required></textarea></label><p>Stored privately on this Folio server for its owner.</p>' + submit("Send feedback"), async () => {
  await api("feedback", {message: modal.querySelector('[name="message"]').value});
  modal.close();
  notice("Feedback sent.");
});
actions.viewFeedback = async () => {
  const result = await api("feedback");
  dialog("Private feedback", result.items.map(item => `<div class="record"><div class="info"><strong>${esc(item.message)}</strong><small>${time(item.created)}</small></div></div>`).join("") || "<p>No feedback yet.</p>");
};
actions.displays = () => (location.hash = "Home/all");
actions.reload = reload;
