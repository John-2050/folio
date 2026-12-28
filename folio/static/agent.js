import {
  $,
  actions,
  api,
  btn,
  data,
  dialog,
  esc,
  icon,
  input,
  load,
  main,
  modal,
  notice,
  perform,
  submit,
  time,
  dim,
} from "./ui.js";

const sample = {
  name: "Garden monitor",
  renderer: "values",
  values: { Temperature: "18 °C", Humidity: "65%" },
};
const json = (value) => JSON.stringify(value, null, 2);
const requestText = (idea, modules) =>
  modules
    ? `Create a Folio module for this request: ${idea}
Use the Folio MCP save_module tool. If MCP is unavailable, return only its JSON arguments so I can paste them into Folio.
Use one of these formats:
{"name":"Notice","renderer":"text","message":"Your text"}
{"name":"Readings","renderer":"values","values":{"Temperature":"18 °C","Humidity":"65%"}}
{"name":"News","renderer":"feed","recipe":{"endpoint":"https://example.org/data.json","path":"items","columns":["title"]},"examples":["Example headline"]}
Use {"name":"Home Assistant","renderer":"home"} for Home Assistant dashboards or doorbells. Only use a public HTTPS JSON feed with no credentials or query parameters. Use a single record by omitting path. Supply sample data for the preview. Do not install the module.`
    : `Create a Folio screen for this request: ${idea}
Call list_modules to get the available module IDs and display sizes. Use save_design to save the screen for review. Do not publish it.`;

async function copy(text, field) {
  try {
    await navigator.clipboard.writeText(text);
    notice("Copied.");
  } catch {
    const hidden = field.type === "password";
    if (hidden) field.type = "text";
    field.focus();
    field.select();
    if (document.execCommand("copy")) {
      if (hidden) field.type = "password";
      notice("Copied.");
    } else notice("Text selected. Use your device’s Copy command.");
  }
}

function showConnection(result, modules) {
  const address = data.state.base + "/mcp";
  const command =
    "codex mcp add folio --url " +
    address +
    " --bearer-token-env-var FOLIO_MCP_TOKEN";
  $("#connection").innerHTML =
    `<div class="bar"><h2>2. Connect via MCP</h2>${btn("agentDone", "Done")}</div>
    <p>Copy the key now. Folio shows it once.</p>
    ${input("url", "Server URL", address, "text", "readonly")}
    <div class="copy-field">${input("token", "Access key", result.token, "password", "readonly autocomplete=off")}${btn("showKey", "Show", "eye")}${btn("copyKey", "Copy key")}</div>
    <h3>Codex CLI</h3><p>Set FOLIO_MCP_TOKEN to the access key in your terminal, then run this command.</p>
    <textarea readonly class="command" aria-label="Codex command">${esc(command)}</textarea>
    <div class="row">${btn("copyCommand", "Copy command")}${btn("testAgent", "Test connection", "refresh-cw")}</div>
    <p id="agentResult" role="status"></p>
    <h3>Other assistants</h3><p>Choose Streamable HTTP, enter the server URL and use the key as a bearer token.</p>`;
  actions.copyKey = () => copy(result.token, $("[name=token]"));
  actions.showKey = (_, button) => {
    const field = $("[name=token]");
    field.type = field.type === "password" ? "text" : "password";
    button.textContent = field.type === "password" ? "Show" : "Hide";
    button.setAttribute("aria-label", button.textContent);
    button.title = button.textContent;
  };
  actions.copyCommand = () => copy(command, $(".command"));
  actions.testAgent = async () => {
    const status = $("#agentResult");
    status.textContent = "Checking MCP…";
    try {
      const test = await api("agents/check", { token: result.token });
      status.textContent =
        "Folio accepted the key and returned " +
        test.tools.length +
        " tools. Check activity after your assistant connects.";
    } catch (e) {
      status.textContent = e.message;
    }
  };
  actions.agentDone = async () => {
    await load();
    if (!modules) actions.backDesigner();
    else agent(true, currentPage);
  };
}

let currentPage;
export function agent(modules, page) {
  currentPage = page;
  const connections = data.state.agents;
  const drafts = modules
    ? data.state.module_drafts
    : data.state.designs.filter((d) => d.agent);
  const title = modules ? "Module drafts" : "Screen drafts";
  const back = modules
    ? btn("extensions", "Modules", "arrow-left")
    : btn("backDesigner", "Designer", "arrow-left");
  page(
    "AI Designer",
    back + btn("agentRefresh", "Check activity", "refresh-cw"),
    `
    <div class="agent-tabs">${btn("developModule", "Modules", "blocks", modules ? "active" : "plain")}${btn("agent", "Screens", "panels-top-left", modules ? "plain" : "active")}</div>
    <div class="agent-grid"><div class="agent-work">
      <section class="agent-brief"><h2>${modules ? "Develop a module" : "Design a screen"}</h2>
        <form id="brief"><label>What should your assistant build?<textarea name="idea" maxlength="1400" required placeholder="${modules ? "A panel showing my greenhouse temperature and humidity" : "A split screen with my calendar and weather"}"></textarea></label>
        <div class="row">${submit("Send prompt")}${btn("prepareRequest", "Prepare request")}${modules ? btn("pasteModule", "Paste module JSON", "plus") + btn("homeAssistant", "Home Assistant", "settings-2") : ""}</div></form>
        <div id="promptState" role="status"></div>
    <div id="requestText" hidden><textarea class="command" readonly aria-label="Assistant request"></textarea><div class="row">${btn("copyRequest", "Copy request", "copy")}${btn("agentRefresh", "Check for drafts", "refresh-cw")}</div></div>
      </section>
      <section><div class="bar"><h2>${title}</h2><span class="badge">${drafts.length}</span></div>
        ${drafts.map((d) => `<div class="record"><span class="tile">${icon(modules ? "blocks" : "panels-top-left")}</span><div class="info"><strong>${esc(d.name)}</strong><small>${modules ? time(d.created) : dim(d.layout)}</small></div>${modules ? btn("viewModule", "Review draft", "eye", "", d.id) + btn("discardModule", "Discard", "trash-2", "plain", d.id) : btn("design", "Open draft", "eye", "", d.id)}</div>`).join("") || "<p>Send the prepared request to your assistant. Saved drafts will appear here.</p>"}
      </section></div>
      <aside class="agent-panel"><section class="assistant-link"><h2>Direct prompts</h2><p>${data.state.assistant.online ? "Codex is connected on your computer." : "Start the Codex connector to send prompts directly."}</p>${data.state.assistant.online ? btn("disconnectAssistant", "Disconnect", "log-out") : btn("setupAssistant", "Connect Codex", "blocks")}</section><section id="connection"><h2>Connect an assistant</h2><p>Use an MCP client to send drafts to Folio. You decide what to install or publish.</p>
        <form id="agent">${input("name", "Connection name", "Codex", "text", 'required maxlength="64"')}${submit("Generate key")}</form></section>
        <section><h2>Connections</h2>${connections.map((c) => `<div class="record"><div class="info"><strong>${esc(c.name)}</strong><small>${c.used ? "Last activity " + time(c.used) : "Waiting for first connection"}</small></div>${btn("revoke", "Revoke", "trash-2", "plain", c.id)}</div>`).join("") || "<p>No keys generated yet.</p>"}</section></aside></div>`,
  );
  const brief = $("#brief");
  const message = $("#promptState");
  const send = brief.querySelector("[type=submit]");
  actions.disconnectAssistant = async () => {
    await api("prompts/disconnect", {});
    await actions.agentRefresh();
  };
  actions.setupAssistant = async () => {
    const result = await api("prompts/connect", {});
    dialog(
      "Connect Codex",
      `<p>Run this connector on the computer signed in to Codex. Enter the URL and key when prompted.</p><a href="/static/codex-assistant.py" download>Download connector</a><code>python codex-assistant.py</code>
    ${input("workerUrl", "Folio URL", data.state.base + "/assistant", "text", "readonly")}
    ${input("workerKey", "Connector key", result.token, "text", "readonly")}
    ${btn("copyWorker", "Copy key")}`,
    );
    actions.copyWorker = () => copy(result.token, $("[name=workerKey]"));
  };
  actions.prepareRequest = () => {
    if (!brief.reportValidity()) return;
    const box = $("#requestText");
    box.hidden = false;
    const field = box.querySelector("textarea");
    field.value = requestText(brief.elements.idea.value.trim(), modules);
    actions.copyRequest = () => copy(field.value, field);
  };
  async function track(job) {
    if (!message.isConnected) return;
    const pending = ["waiting", "running"].includes(job.status);
    send.disabled = pending;
    if (!pending) {
      message.textContent = job.message || "Your draft is ready.";
      if (job.status === "ready") {
        await load();
        if (!message.isConnected) return;
        agent(modules, page);
        if (job.kind === (modules ? "module" : "screen"))
          $("#promptState").textContent = "Your draft is ready below.";
      }
      return;
    }
    message.textContent =
      job.status === "waiting"
        ? "Waiting for Codex…"
        : "Codex is preparing your draft…";
    setTimeout(async () => {
      if (!message.isConnected) return;
      try {
        const latest = (await api("prompts")).job;
        if (latest?.id === job.id) await track(latest);
        else send.disabled = false;
      } catch (e) {
        message.textContent = e.message;
        send.disabled = false;
      }
    }, 2500);
  }
  const job = data.state.assistant.job;
  if (job && ["waiting", "running"].includes(job.status)) track(job);
  brief.onsubmit = async (event) => {
    event.preventDefault();
    send.disabled = true;
    try {
      const result = await api("prompts", {
        kind: modules ? "module" : "screen",
        prompt: brief.elements.idea.value,
      });
      track({ id: result.id, status: "waiting" });
    } catch (e) {
      message.textContent = e.message;
      send.disabled = false;
    }
  };
  $("#agent").onsubmit = (event) => {
    event.preventDefault();
    const form = event.target;
    const button = form.querySelector("button");
    button.disabled = true;
    perform(async () => {
      try {
        const result = await api("agents", { name: form.elements.name.value });
        if (form.isConnected) showConnection(result, modules);
      } finally {
        button.disabled = false;
      }
    });
  };
  actions.agentRefresh = async () => {
    const brief = $("#brief");
    const request = $("#requestText");
    const active = $("#agentResult") ? $("#connection") : null;
    await load();
    if (!brief.isConnected) return;
    agent(modules, page);
    $("#brief").replaceWith(brief);
    $("#requestText").replaceWith(request);
    if (active) $("#connection").replaceWith(active);
    notice("Connections and drafts refreshed.");
  };
  actions.revoke = (id) =>
    dialog(
      "Revoke access",
      `<p>Disconnect ${esc(data.state.agents.find((a) => a.id === id).name)} from Folio?</p>${submit("Revoke key")}`,
      async () => {
        await api("agents/" + id + "/revoke", {});
        modal.close();
        await actions.agentRefresh();
      },
    );
  actions.discardModule = (id) =>
    dialog(
      "Discard module?",
      `<p>Remove this draft from AI Designer?</p>${submit("Discard draft")}`,
      async () => {
        await api("agents/modules/" + id + "/discard", {});
        modal.close();
        await actions.agentRefresh();
      },
    );
  actions.viewModule = async (id) =>
    editModule(await api("agents/modules/" + id), id);
  actions.pasteModule = () => editModule(null);
}

function editModule(spec, draft = null) {
  currentPage(
    "Module preview",
    btn("moduleBack", "AI Designer", "arrow-left"),
    `<div class="agent-grid"><section><h2>Module definition</h2><form id="moduleSpec">
  <label>JSON from your assistant<textarea name="spec" spellcheck="false" required placeholder="Paste the module definition here">${spec ? esc(json(spec)) : ""}</textarea></label>
  <div class="row">${submit("Preview module")}${btn("moduleSample", "Load example")}</div><p class="error" role="alert"></p></form></section>
  <section id="modulePreview"><h2>Display preview</h2><p>Preview your module before installing it.</p></section></div>`,
  );
  const form = $("#moduleSpec");
  const box = form.elements.spec;
  const preview = $("#modulePreview");
  let ticket;
  const invalidate = () => {
    ticket = null;
    preview.innerHTML =
      "<h2>Display preview</h2><p>Preview your changes to install this module.</p>";
  };
  box.oninput = invalidate;
  actions.moduleBack = () => agent(true, currentPage);
  actions.moduleSample = () => {
    box.value = json(sample);
    invalidate();
  };
  form.onsubmit = async (e) => {
    e.preventDefault();
    const button = form.querySelector("button");
    button.disabled = true;
    try {
      const value = JSON.parse(box.value);
      const result = await api("agents/modules/preview", {
        draft,
        spec: value,
      });
      if (
        !form.isConnected ||
        JSON.stringify(value) !== JSON.stringify(JSON.parse(box.value))
      )
        return;
      const m = result.manifest;
      ticket = result.ticket;
      $(".error").textContent = "";
      preview.innerHTML = `<h2>${esc(m.name)}</h2><div class="preview"><img alt="E-paper preview" src="data:image/png;base64,${result.image}"></div>
        ${m.id==="folio.native-home"?"<p>Example readings. Connect Home Assistant to choose your own entities.</p>":""}
        ${m.recipe ? "<p>Example data. Installing will fetch this public feed hourly.</p><code>" + esc(m.recipe.endpoint) + "</code>" : ""}
        ${result.warnings.map((w) => '<p class="warning">' + esc(w.message) + "</p>").join("")}
        ${m.id === "folio.native-home" || /home assistant|doorbell/i.test(m.name) ? btn("homeAssistant", "Connect Home Assistant", "settings-2", "primary") : btn("installDraft", "Install module", "plus", "primary")}`;
    } catch (error) {
      if (!form.isConnected) return;
      invalidate();
      $(".error").textContent =
        error instanceof SyntaxError
          ? "Paste valid JSON from your assistant."
          : error.message;
    } finally {
      button.disabled = false;
    }
  };
  actions.installDraft = async (_, button) => {
    if (!ticket) return;
    button.disabled = true;
    try {
      const result = await api("agents/modules/install", { ticket });
      await load();
      actions.connect(result.id);
      notice("Module installed.");
    } catch (err) {
      invalidate();
      $(".error").textContent = err.message;
    }
  };
  if (spec) form.requestSubmit();
}
