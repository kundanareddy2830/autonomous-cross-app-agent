"use strict";

const el = (id) => document.getElementById(id);
const node = (tag, text = "", className = "") => {
  const result = document.createElement(tag);
  if (text !== "") result.textContent = String(text);
  if (className) result.className = className;
  return result;
};
const button = (label, handler, style = "secondary compact") => {
  const result = node("button", label, style);
  result.type = "button";
  result.addEventListener("click", handler);
  return result;
};
const validId = (value) => typeof value === "string" && /^[a-f0-9]{32}$/.test(value);
const storageKey = "workspace-assistant-ui-v1";
const storage = (() => {
  try { return JSON.parse(localStorage.getItem(storageKey)) || {}; } catch { return {}; }
})();
const state = {
  caps: {}, tools: [], files: [], selected: new Set(), chats: [], turns: [], extra: [],
  history: [],
  active: null, run: null, busy: false,
};
const examples = [
  ["Reporting", "Prepare the business reporting workflow for the quarterly review."],
  ["Inventory", "Prepare the inventory replenishment workflow and warehouse handoff."],
  ["Coordination", "Coordinate the portal launch with the project coordination workflow."],
];
const statuses = {
  pending: "Waiting to run", verified: "Verified", uncertain: "Needs attention", blocked: "Waiting for earlier work",
  "approval-stale": "Approval expired", "source-unverified": "Couldn’t verify the source",
  "budget-blocked": "Execution limit reached", "needs-approval": "Needs approval",
};
const operations = {
  "managed-file": "Manage files", "windows-application": "Use a Windows app", "windows-notepad": "Use Notepad",
  "windows-screenshot": "Capture the Notepad window", "browser-workflow": "Use the browser",
  "browser-download": "Download from the browser", "search-web": "Search the web", "extract-website": "Read a website",
  "send-gmail-draft": "Send email", "create-gmail-draft": "Create email draft",
  "write-google-sheet": "Update spreadsheet", "write-selected-sheet": "Update selected row", "insert-google-event": "Create calendar event",
  "create-calendar-event": "Create calendar event", "upload-drive-binary": "Upload to Google Drive", "upload-drive-text": "Upload to Google Drive",
  sheets: "Update spreadsheet", calendar: "Create calendar event", "gmail-draft": "Create email draft",
};
const fieldLabels = {
  to: "To", subject: "Subject", body: "Body", target: "Destination", range: "Spreadsheet range",
  sendUpdates: "Notify attendees", draft_id: "Draft ID", mimeType: "File type", url: "Website",
  method: "Request method", content_type: "Content type", sha256: "File fingerprint", input: "Requested action",
  provider: "Model", observation: "Observation", expect_text: "Expected confirmation",
  credential_state_sha256: "Session fingerprint", page_sha256: "Page fingerprint", application_binding: "Application fingerprint",
};
const labelFor = (key) => fieldLabels[key] || key.replaceAll("_", " ").replace(/^./, (c) => c.toUpperCase());
const has = (name) => state.tools.some((tool) => tool.name === name) || state.caps.operator_tools?.includes(name);
const isDynamic = () => state.caps.execution === "dynamic-local";
const findTask = (task, run = state.run) => run?.steps.find((item) => (item.id || item.app) === task);
const taskLabel = (task, run) => findTask(task, run)?.label || operations[findTask(task, run)?.app] || task;
const persist = () => {
  const prior = Array.isArray(storage.history) ? storage.history : [];
  const links = new Map(prior.filter((item) => item && validId(item.id)).map(({id, run}) => [id, run]));
  for (const {id, run} of state.history) links.set(id, run);
  try { localStorage.setItem(storageKey, JSON.stringify({history: [...links].slice(-50).map(([id, run]) => ({id, run})),
    active: state.active, run: state.run?.id || null})); } catch {}
};
const scrollEnd = () => requestAnimationFrame(() => { el("scroll-area").scrollTop = el("scroll-area").scrollHeight; });
function notice(text) { el("notice").textContent = text; el("notice").hidden = !text; }
function dialog(title, ...content) {
  el("dialog-title").textContent = title;
  el("dialog-body").replaceChildren(...content);
  if (!el("dialog").open) el("dialog").showModal();
}
function closeDialog() { if (el("dialog").open) el("dialog").close(); }
function lockUI(locked) {
  document.querySelector("main").setAttribute("aria-busy", String(locked));
  document.querySelectorAll("button").forEach((control) => {
    if (locked && !control.disabled) { control.dataset.busy = "1"; control.disabled = true; }
    if (!locked && control.dataset.busy) { delete control.dataset.busy; control.disabled = false; }
  });
  if (!locked) updateApproval();
}
async function api(path, body) {
  const response = await fetch(path, body === undefined ? {cache: "no-store"} : {
    method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body),
  });
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || "Request failed. Check the saved workspace state.");
  return result;
}
async function perform(text, action) {
  if (state.busy) return;
  state.busy = true;
  notice("");
  el("working-text").textContent = text;
  el("working").hidden = false;
  lockUI(true);
  scrollEnd();
  try { await action(); }
  catch (error) { notice(error instanceof Error ? error.message : "The workspace request failed."); }
  finally {
    state.busy = false;
    el("working").hidden = true;
    lockUI(false);
    scrollEnd();
  }
}
function review(title, copy, body, label, action) {
  const agree = button(label, () => {
    closeDialog();
    return perform(copy.running || "Preparing…", action);
  }, "primary");
  dialog(title, node("p", copy.description), ...(body ? [body] : []), agree);
}
function mode(value, focus = false) {
  el("compose-mode").value = state.caps.conversation && value === "chat" ? "chat" : "plan";
  const chat = el("compose-mode").value === "chat";
  el("goal").maxLength = chat ? 3000 : 500;
  el("goal").placeholder = chat ? "Message Workspace Agent…" : "Describe the task you want to plan…";
  el("send").setAttribute("aria-label", chat ? "Review message" : "Review plan request");
  el("composer-caption").textContent = chat ? "You review anything shared with the model." : "Actions require your approval.";
  if (focus) el("goal").focus();
}
function suggestion(icon, title, text, action) {
  const content = button("", action, "suggestion");
  const glyph = node("span", icon, "tile-icon");
  glyph.setAttribute("aria-hidden", "true");
  const copy = node("span");
  copy.append(node("strong", title), node("small", text));
  content.append(glyph, copy);
  return content;
}
function renderCapabilities() {
  const caps = state.caps;
  const workingMode = caps.mock_demo ? "Offline demonstration" :
    isDynamic() ? (caps.planning === "recorded-model" ? "Recorded planning" : "Local workspace") :
    caps.execution === "google" ? "Google workspace" : "Offline planning";
  el("mode").textContent = workingMode;
  el("attach").hidden = !isDynamic();
  el("toolbox").hidden = !(caps.operator_tools?.length || caps.desktop_applications?.length);
  el("compose-mode-label").hidden = !caps.conversation;
  el("welcome-copy").textContent = caps.conversation ? "Ask a question, work with files, or plan a task. You review actions before they run." :
    "Choose an example or describe a workflow to review before running.";
  const fill = (text, choice) => { el("goal").value = text; mode(choice, true); };
  const items = caps.conversation ? [
    suggestion("◉", "Explore an idea", "Ask a question or get an explanation.", () => fill("Explain how I can turn a set of notes into an action plan.", "chat")),
    suggestion("◫", "Plan a task", "Review the steps before any action runs.", () => fill("Turn my selected notes into an organized checklist.", "plan")),
    suggestion("＋", "Work with files", "Attach a document or spreadsheet.", () => el("file-input").click()),
  ] : examples.map(([title, text]) => suggestion("◫", title, "Preview this workflow.", () => fill(text, "plan")));
  el("suggestions").replaceChildren(...items);
}
function renderHistory() {
  const item = (title, handler, current) => {
    const result = button(title, handler, "quiet history-button");
    result.title = title;
    if (current) result.setAttribute("aria-current", "true");
    return result;
  };
  const chats = state.history.map((chat) => item(chat.title || "Conversation", () => openChat(chat.id), state.active === chat.id));
  const workflows = state.chats.map((run) => item(run.objective || "Saved workflow", () => openRun(run.id, true), state.run?.id === run.id));
  el("chat-history").replaceChildren(...(chats.length ? chats : [node("p", "No conversations yet.")]));
  el("workflow-history").replaceChildren(...(workflows.length ? workflows : [node("p", "No saved workflows yet.")]));
}
function toggleSidebar(open = false) {
  el("sidebar").classList.toggle("open", open);
  el("menu-toggle").setAttribute("aria-expanded", String(open));
}
function renderChat() {
  const messages = [...state.turns, ...state.extra];
  el("welcome").hidden = Boolean(messages.length || state.run);
  const rows = messages.map((item) => {
    const row = node("article", "", "message " + (item.role === "user" ? "user" : "assistant"));
    if (item.role !== "user") {
      const icon = node("span", "✦", "tile-icon");
      icon.setAttribute("aria-hidden", "true");
      row.append(icon);
    }
    const content = node("div");
    const role = node("span", item.role === "user" ? "You" : "Workspace Agent", "sr-only");
    const bubble = node("div", item.text, "bubble");
    content.append(role, bubble);
    if (item.kind === "workflow" && item.objective) {
      content.append(button("Review workflow request", () => reviewPlan(item.objective), "secondary compact message-action"));
    }
    row.append(content);
    return row;
  });
  el("messages").replaceChildren(...rows);
  const title = state.history.find((item) => item.id === state.active)?.title;
  el("thread-title").textContent = title || (state.run ? "Workflow" : "New conversation");
  renderHistory();
}
function newChat() {
  if (state.busy) return;
  state.active = null;
  state.turns = [];
  state.extra = [];
  state.run = null;
  state.selected.clear();
  el("goal").value = "";
  renderAttachments();
  renderRun();
  renderChat();
  persist();
  notice("");
  toggleSidebar();
  mode("chat", true);
}
function rememberConversation(data) {
  const title = data.messages.find((item) => item.role === "user")?.text.replace(/\s+/g, " ").slice(0, 65) || "Conversation";
  const prior = state.history.find((entry) => entry.id === data.id);
  const entry = {id: data.id, title, run: prior?.run || null};
  state.history = [entry, ...state.history.filter((item) => item.id !== data.id)].slice(0, 25);
  state.active = data.id;
  state.turns = data.messages;
  state.extra = [];
  persist();
}
function openChat(id) {
  return perform("Opening conversation…", async () => {
    const messages = await api("/api/conversation/" + encodeURIComponent(id));
    const runId = state.history.find((entry) => entry.id === id)?.run;
    const saved = validId(runId) ? await api("/api/run/" + runId).catch(() => null) : null;
    state.run = saved;
    rememberConversation(messages);
    renderRun();
    renderChat();
    mode("chat");
    toggleSidebar();
  });
}
async function loadHistory() {
  if (isDynamic()) state.chats = (await api("/api/runs")).runs;
  renderHistory();
}
function openRun(id, separate = false) {
  return perform("Opening saved workflow…", async () => {
    if (separate) { state.active = null; state.turns = []; state.extra = []; }
    await handleRun(await api("/api/run/" + encodeURIComponent(id)), false);
    toggleSidebar();
  });
}
function reviewPlan(goal, fromComposer = false) {
  if (!goal || goal.length > 500) return notice("Enter a task objective of up to 500 characters.");
  const send = async () => {
    const saved = await api("/api/preview", {goal, ...(isDynamic() ? {files: Array.from(state.selected)} : {})});
    if (fromComposer) {
      state.extra.push({role: "user", text: goal});
      el("goal").value = "";
    }
    await handleRun(saved);
  };
  const description = state.caps.planning === "configured-model" ?
    "The configured model receives this objective and selected source names. File contents are shared only by a separate approval when required." :
    "Prepare a plan with the current workspace settings. Review any actions before they run.";
  const preview = node("div");
  preview.append(node("p", goal, "preserve"));
  if (state.selected.size) preview.append(node("p", "Selected files: " + Array.from(state.selected).join(", ")));
  review("Prepare a workflow", {description, running: "Preparing workflow…"}, preview, "Prepare plan", send);
}
function reviewMessage(text) {
  const preview = node("div");
  preview.append(node("p", text, "preserve"));
  if (state.turns.length) {
    const prior = node("details");
    prior.append(node("summary", "Recent messages included"),
      ...state.turns.slice(-6).map((message) => node("p", (message.role === "user" ? "You: " : "Agent: ") + message.text, "preserve")));
    preview.append(prior);
  }
  review("Send to the configured model", {
    description: "Your message and recent conversation will be shared to prepare a reply.",
    running: "Waiting for the model…",
  }, preview, "Send message", async () => {
    const next = await api("/api/conversation", {message: text, id: state.active, authorize_content: true});
    rememberConversation(next);
    el("goal").value = "";
    renderChat();
  });
}

const permissions = [
  ["google", "I approve the displayed Google destinations and changes."],
  ["send", "I approve sending the displayed email."],
  ["content", "I approve sharing the displayed sources with the model."],
  ["operator", "I approve the displayed tool actions and destinations."],
  ["submission", "I approve the displayed browser submission."],
];
function describe(value) {
  const list = node("dl", "", "facts");
  const append = (label, item, submittedBody = false) => {
    if (Array.isArray(item)) {
      if (!item.length) { list.append(node("dt", label), node("dd", "None")); return; }
      item.forEach((entry, index) => append(item.length === 1 ? label : label + " " + (index + 1), entry, submittedBody));
    } else if (item && typeof item === "object") {
      for (const [key, entry] of Object.entries(item)) {
        if (!submittedBody && /sha256|fingerprint|^digest$|application_binding/.test(key)) continue;
        const name = submittedBody ? key : labelFor(key);
        append(label ? label + " · " + name : name, entry, submittedBody || key === "body");
      }
    } else if (item !== undefined && (item !== null || submittedBody)) {
      list.append(node("dt", label), node("dd", item === null ? "Null" : typeof item === "boolean" ? (item ? "Yes" : "No") : item === "" ? "(empty)" : item));
    }
  };
  append("", value);
  return list;
}
function actionCard(title, facts) {
  const card = node("article", "", "action");
  card.append(node("h3", title), describe(facts));
  return card;
}
function operatorFacts(action) {
  const info = action.input;
  if (typeof info === "string") {
    return action.destination ? {destination: action.destination, query: info} : {address: info};
  }
  if (info?.steps) {
    const steps = info.steps.map((step) => {
      const copy = {...step};
      if (copy.file) {
        try { copy.file = JSON.parse(copy.file); } catch {}
      }
      return copy;
    });
    const request = info.request ? {...info.request} : null;
    if (request?.content_type === "application/json" && typeof request.body === "string") {
      try {
        const payload = JSON.parse(request.body);
        if (payload && typeof payload === "object") request.body = payload;
      } catch {}
    }
    return {steps, ...(request ? {submission: request} : {}), expect_text: info.expect_text};
  }
  return info ?? {};
}
function pendingActions(run) {
  const actions = [];
  const required = new Set();
  if (run.planner === "dynamic-local") {
    const external = run.external_actions || {};
    const operator = run.operator_actions || {};
    const disclosures = run.content_disclosures || [];
    for (const [target, action] of Object.entries(external)) {
      const tool = target.split(":")[0];
      required.add("google");
      if (tool === "send-gmail-draft") required.add("send");
      let facts;
      if (tool === "send-gmail-draft" || tool === "create-gmail-draft") facts = {...action.payload};
      else if (tool.startsWith("upload-drive")) facts = {destination: "Google Drive · My Drive", ...action.payload};
      else facts = {destination: action.target, ...(action.range ? {range: action.range} : {}),
        ...action.payload, ...(action.attendees !== undefined ? {attendees: action.attendees} : {}),
        ...(action.sendUpdates ? {sendUpdates: action.sendUpdates === "none" ? "No notifications" : action.sendUpdates} : {})};
      actions.push(actionCard(operations[tool] || "Change Google Workspace", facts));
    }
    for (const decision of Object.values(operator)) {
      required.add("operator");
      if (decision.input?.request) required.add("submission");
      const card = actionCard(operations[decision.tool] || "Use a tool", operatorFacts(decision));
      const request = decision.input?.request;
      if (request?.content_type === "application/json") {
        const exact = node("details");
        exact.append(node("summary", "Exact request body"), node("p", request.body, "exact-body"));
        card.append(exact);
      }
      actions.push(card);
    }
    for (const disclosure of disclosures) {
      required.add("content");
      const sources = Object.values(disclosure.sources || {}).map(([from, field]) =>
        from.startsWith("drive:") ? from.slice(6) + " · " + field : taskLabel(from, run));
      actions.push(actionCard("Share selected sources with the model", {
        destination: disclosure.destination, provider: disclosure.model, objective: disclosure.objective, sources,
      }));
    }
    for (const write of run.writes || []) {
      if (write.google_action || hasOperatorTool(run, write) || disclosures.some((item) => item.task === write.task)) continue;
      actions.push(actionCard(write.title || "Create a local file", {file: write.path?.split("/").pop()}));
    }
  } else if (!run.approved || run.planner === "horizon-catalog") {
    for (const [target, values] of Object.entries(run.proposed || {})) {
      const app = target.split(":")[0];
      const {source_outputs: sourceOutputs, ...payload} = values;
      actions.push(actionCard(operations[app] || "Run approved workflow action",
        { ...(run.mode === "google" ? {destination: target} : {}), ...payload,
          ...(sourceOutputs ? {earlier_outputs: sourceOutputs.split(", ").map((item) => operations[item.split(":")[0]] || "Earlier verified task")} : {})}));
    }
  }
  return {actions, required};
}
function hasOperatorTool(run, write) {
  const exact = write.tool + ":" + run.id + "/" + write.task;
  return Object.hasOwn(run.operator_actions || {}, exact);
}
function updateApproval() {
  const checks = [...el("permissions").querySelectorAll("input")];
  el("approve").disabled = state.busy || checks.some((box) => !box.checked);
}
function renderApproval(run) {
  if (!run) { el("approval").hidden = true; return false; }
  const {actions, required} = pendingActions(run);
  el("approval").hidden = !actions.length;
  el("approval-actions").replaceChildren(...actions);
  el("permissions").hidden = !required.size;
  el("permissions").replaceChildren(node("legend", "Confirm permissions"));
  for (const [key, label] of permissions) {
    if (!required.has(key)) continue;
    const check = node("input");
    check.type = "checkbox";
    check.name = key;
    check.addEventListener("change", updateApproval);
    const wrapper = node("label", "", "check");
    wrapper.append(check, node("span", label));
    el("permissions").append(wrapper);
  }
  el("approve").textContent = run.paused ? "Approve actions" : "Approve and run";
  updateApproval();
  return Boolean(actions.length);
}
function verifiedLink(run, artifact) {
  if (!validId(run.id) || typeof artifact.task !== "string" || !/^[a-z][a-z0-9-]{0,31}$/.test(artifact.task)) return null;
  const expected = "/api/artifact/" + run.id + "/" + artifact.task;
  return artifact.download === expected ? expected : null;
}
function artifactRow(run, artifact) {
  const link = verifiedLink(run, artifact);
  if (!link) return null;
  const task = findTask(artifact.task, run);
  const row = node("div", "", "artifact");
  row.append(node("span", "↓", "tile-icon"), node("strong", artifact.path?.split("/").pop() || "Verified file"));
  if (task?.app === "managed-file") row.append(button("View result", () => showManaged(link)));
  if (state.caps.adaptive_planning && ["browser-workflow", "windows-application"].includes(task?.app)) {
    row.append(button("Plan next step", () => askOperatorContext(run, task)));
  }
  const anchor = node("a", "Download");
  anchor.href = link;
  anchor.download = "";
  row.append(anchor);
  return row;
}
function renderRun() {
  const run = state.run;
  el("run").hidden = !run;
  const pending = renderApproval(run);
  if (!run) return;
  const steps = run.steps || [];
  const finished = steps.filter((step) => step.status === "verified").length;
  const allDone = Boolean(steps.length && finished === steps.length);
  const uncertain = steps.some((step) => ["uncertain", "approval-stale", "source-unverified", "budget-blocked"].includes(step.status));
  const simulated = (run.mode === "simulated" && !isDynamic()) || state.caps.mock_demo;
  const status = run.paused ? "Paused" : allDone ? "Complete" : uncertain ? "Needs attention" : pending ? "Needs approval" : "In progress";
  el("run-status").textContent = status;
  el("summary").textContent = (steps.length ? finished + " of " + steps.length + " tasks verified" :
    "No supported tasks in this plan") + (simulated ? " · Offline demonstration" : "");
  el("progress").setAttribute("aria-valuemax", String(Math.max(steps.length, 1)));
  el("progress").setAttribute("aria-valuenow", String(finished));
  el("progress-fill").style.width = (steps.length ? 100 * finished / steps.length : 0) + "%";
  el("steps").replaceChildren(...steps.map((step) => {
    const row = node("li");
    const mark = node("span", step.status === "verified" ? "✓" : "○", "step-mark");
    mark.setAttribute("aria-hidden", "true");
    row.append(mark, node("strong", step.label || operations[step.app] || "Workflow task"),
      node("span", statuses[step.status] || "Waiting"));
    return row;
  }));
  el("intervention").hidden = !uncertain;
  el("intervention").textContent = "Some actions need attention. Rechecking saved progress won’t repeat an action with an uncertain outcome.";
  el("unsupported").hidden = !run.unsupported?.length;
  el("unsupported").textContent = "This part isn’t supported: " + (run.unsupported || []).join(" · ");
  el("artifacts").replaceChildren(...(run.artifacts || []).map((artifact) => artifactRow(run, artifact)).filter(Boolean));
  const controls = [button("Refresh progress", () => openRun(run.id))];
  if (run.paused) controls.push(button("Resume workflow", () => setPause(run.id, false)));
  if (!run.paused && !allDone && run.approved && steps.length) {
    controls.push(button("Continue approved work", () => advance(run.id)));
    if (isDynamic()) controls.push(button("Pause workflow", () => setPause(run.id, true)));
  }
  if (state.caps.adaptive_planning && !allDone && steps.length && !steps.some((step) => step.dispatched && step.status !== "verified")) {
    controls.push(button("Revise remaining work", () => askReplan(run)));
  }
  el("run-actions").replaceChildren(...controls);
  const metrics = node("p", "Remaining calls: " + run.remaining + " · Workflow ID: " + run.id);
  const list = node("ul");
  for (const step of steps) {
    if (step.needs?.length) list.append(node("li", (step.label || step.app) + " follows " + step.needs.map((task) => taskLabel(task, run)).join(", ")));
  }
  const recent = node("ul");
  for (const event of (run.events || []).slice(-25)) recent.append(node("li", [event.event.replaceAll("-", " "), event.task, event.reason].filter(Boolean).join(" · ")));
  el("advanced-body").replaceChildren(metrics, list, recent);
}
async function handleRun(run, remember = true) {
  state.run = run;
  if (remember && state.active) {
    const active = state.history.find((entry) => entry.id === state.active);
    if (active) active.run = run.id;
  }
  persist();
  renderRun();
  renderChat();
  if (remember) await loadHistory().catch(() => {});
}
function advance(id) {
  return perform("Running approved actions and checking results…", async () => {
    await handleRun(await api("/api/advance", {id}));
  });
}
function setPause(id, paused) {
  return perform(paused ? "Pausing workflow…" : "Resuming workflow…", async () => {
    await handleRun(await api(paused ? "/api/pause" : "/api/resume", {id}));
  });
}
function approve() {
  const run = state.run;
  if (!run || el("approve").disabled) return;
  const body = run.planner === "dynamic-local" ? {id: run.id, digest: run.approval_digest} : {id: run.id, writes: run.proposed};
  el("permissions").querySelectorAll("input:checked").forEach((box) => { body["authorize_" + box.name] = true; });
  return perform(run.paused ? "Saving your approval…" : "Running approved actions and checking results…", async () => {
    const approved = await api("/api/approve", body);
    await handleRun(approved, false);
    if (!approved.paused) await handleRun(await api("/api/advance", {id: approved.id}));
  });
}

function formField(form, key, label, options = {}) {
  const wrapper = node("label", "", "field");
  const field = node(options.choices ? "select" : options.multiline ? "textarea" : "input");
  field.name = key;
  field.setAttribute("aria-label", label);
  if (options.choices) {
    for (const [value, title] of options.choices) {
      const option = node("option", title);
      option.value = value;
      field.append(option);
    }
  } else {
    if (!options.multiline) field.type = options.type || "text";
    if (options.max) field.maxLength = options.max;
    if (options.placeholder) field.placeholder = options.placeholder;
  }
  if (options.value !== undefined) field.value = options.value;
  field.required = options.required !== false;
  wrapper.append(node("span", label), field);
  form.insertBefore(wrapper, form.querySelector('button[type="submit"]'));
  return field;
}
function simpleForm(title, description, fields, callToAction, handler) {
  const form = node("form");
  fields.forEach(([key, label, options]) => formField(form, key, label, options));
  const submit = node("button", callToAction, "primary");
  submit.type = "submit";
  form.append(submit);
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    handler(Object.fromEntries(new FormData(form)));
  });
  dialog(title, ...(description ? [node("p", description)] : []), form);
  return form;
}
function askReplan(run) {
  simpleForm("Revise remaining work", "The model receives this instruction, task information and source names. Completed actions remain in the workflow. Any changed actions need a new approval.",
    [["goal", "What should change?", {max: 500, multiline: true}]], "Send revision request", (input) => {
      closeDialog();
      return perform("Reviewing remaining work…", async () => {
        await handleRun(await api("/api/replan", {id: run.id, goal: input.goal.trim(), authorize_content: true}));
      });
    });
}
function operatorObservation(value) {
  const summary = node("div");
  summary.append(describe({destination: value.destination, provider: value.provider, objective: value.objective, observation: value.observation}));
  return summary;
}
function askOperatorContext(run, task) {
  simpleForm("Plan the next step", "Choose what to do with this verified observation. You can review exactly what would leave this computer before sending it.",
    [["goal", "What should happen next?", {max: 500, multiline: true}]], "Review what will be shared", (input) => {
      closeDialog();
      return perform("Preparing disclosure preview…", async () => {
        const request = {id: run.id, task: task.id, goal: input.goal.trim()};
        const value = await api("/api/operator/context", request);
        review("Share the observation", {
          description: "Review the exact page or application observation below. Sharing it prepares a proposal and runs no action.",
          running: "Preparing the next action…",
        }, operatorObservation(value), "Share and plan", async () => {
          await handleRun(await api("/api/operator/plan", {...request, digest: value.digest, authorize_content: true}));
        });
      });
    });
}
function previewOperator(tool, recipe, goal) {
  closeDialog();
  return perform("Preparing action for review…", async () => {
    await handleRun(await api("/api/operator/preview", {tool, recipe, goal}));
  });
}
function toolMenu() {
  const list = node("nav");
  if (has("managed-file")) list.append(button("Manage workspace files", managedMenu));
  if (has("browser-workflow")) list.append(button("Inspect a page in Edge", () =>
    simpleForm("Inspect a web page", "Use a public HTTPS site enabled for this workspace.", [["url", "Website URL", {type: "url", max: 2048}]],
      "Review browser action", ({url}) => previewOperator("browser-workflow", {
        steps: [{action: "navigate", url}, {action: "inspect"}],
      }, "Inspect a web page"))));
  if (has("search-web")) list.append(button("Search the web", () =>
    simpleForm("Search the web", "The approved query is shared with the configured search provider.", [["query", "Search terms", {max: 200}]],
      "Review query", ({query}) => previewOperator("search-web", query, "Search the public web"))));
  if (has("extract-website")) list.append(button("Read website text", () =>
    simpleForm("Read website text", "Retrieve text from one public HTTPS page.", [["url", "Website URL", {type: "url", max: 2048}]],
      "Review website action", ({url}) => previewOperator("extract-website", url, "Read a public website"))));
  if (has("windows-application") && state.caps.desktop_applications?.length) list.append(button("Use a Windows app", () =>
    simpleForm("Use a Windows app", "Select a configured application. Inspect its verified result to plan a follow-up.",
      [["app", "Application", {choices: state.caps.desktop_applications.map((app) => [app, app.replaceAll("-", " ")])}],
        ["action", "Action", {choices: [["launch", "Open app"], ["inspect", "Inspect workspace window"], ["close", "Close unedited window"]]}]],
      "Review Windows action", (values) => previewOperator("windows-application", values, "Use a Windows app"))));
  if (has("windows-notepad")) list.append(button("Use Notepad", () => {
    const form = simpleForm("Use Notepad", "Actions are limited to a workspace Notepad window.",
      [["action", "Action", {choices: [["launch", "Open a blank window"], ["inspect", "Inspect text"], ["set-text", "Enter text"],
        ["clear-editor", "Clear text"], ["close-empty", "Close empty window"], ...(has("windows-screenshot") ? [["screenshot", "Capture window"]] : [])]}]],
      "Review Notepad action", ({action, text}) => previewOperator(action === "screenshot" ? "windows-screenshot" : "windows-notepad",
        {action, ...(action === "set-text" ? {text} : {})}, "Use Notepad"));
    const text = formField(form, "text", "Text to enter", {max: 4000, multiline: true, required: false});
    const update = () => { text.parentElement.hidden = form.elements.action.value !== "set-text"; };
    form.elements.action.addEventListener("change", update);
    update();
  }));
  dialog("Workspace tools", node("p", "Choose an enabled tool. You’ll see the action before it runs."), list);
}
function managedMenu() {
  const form = simpleForm("Manage workspace files", "Choose a path inside the workspace’s managed folder.",
    [["action", "Action", {choices: [["list", "List files"], ["search", "Find files"], ["read", "Read a file"], ["mkdir", "Create a folder"]]}],
      ["path", "Relative path", {value: ".", max: 180}]], "Review file action",
    ({action, path, query}) => previewOperator("managed-file", {action, path, ...(action === "search" ? {query} : {})}, "Manage workspace files"));
  const query = formField(form, "query", "Filename contains", {max: 80, required: false});
  const update = () => {
    const searching = form.elements.action.value === "search";
    query.parentElement.hidden = !searching;
    query.required = searching;
  };
  form.elements.action.addEventListener("change", update);
  update();
}
function managedRead(path) {
  previewOperator("managed-file", {action: "read", path}, "Read a managed file");
}
function showManaged(link) {
  return perform("Opening verified file result…", async () => {
    const result = await api(link);
    const content = node("div");
    if (Array.isArray(result.entries)) {
      const list = node("nav");
      for (const entry of result.entries) {
        const path = result.path === "." ? entry.name : result.path + "/" + entry.name;
        list.append(button((entry.directory ? "Folder · " : "File · ") + entry.name, () => {
          if (entry.directory) previewOperator("managed-file", {action: "list", path}, "List a managed folder");
          else managedRead(path);
        }));
      }
      if (!result.entries.length) list.append(node("p", "No matching files."));
      content.append(list);
    } else if (typeof result.text === "string") {
      content.append(node("p", result.text, "preserve"));
      if (/^[a-f0-9]{64}$/.test(result.sha256)) {
        content.append(simpleTransferControls(result));
      }
    } else {
      content.append(describe({file: result.path || result.directory, action: result.action, bytes: result.bytes}));
    }
    dialog("Verified file result", content);
  });
}
function simpleTransferControls(file) {
  const form = node("form");
  formField(form, "action", "Next file action", {choices: [["copy", "Copy"], ["rename", "Rename"], ["move", "Move"]]});
  formField(form, "destination", "New relative path", {max: 180});
  const submit = node("button", "Review file change", "secondary compact");
  submit.type = "submit";
  form.append(submit);
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    const values = Object.fromEntries(new FormData(form));
    previewOperator("managed-file", {...values, path: file.path, sha256: file.sha256}, "Change a managed file");
  });
  return form;
}
function renderAttachments() {
  el("attachments").hidden = !state.selected.size;
  el("attachments").replaceChildren(...Array.from(state.selected, (name) => {
    const chip = node("span", name, "chip");
    const remove = button("×", () => { state.selected.delete(name); renderAttachments(); }, "");
    remove.setAttribute("aria-label", "Deselect " + name);
    chip.append(remove);
    return chip;
  }));
}
async function refreshFiles() {
  if (isDynamic()) state.files = (await api("/api/files")).files;
}
function showFiles() {
  return perform("Loading workspace files…", async () => {
    await refreshFiles();
    const list = node("nav");
    for (const {name} of state.files) {
      const selectFile = button((state.selected.has(name) ? "✓ " : "") + name, () => {
        if (state.selected.has(name)) state.selected.delete(name);
        else state.selected.add(name);
        selectFile.textContent = (state.selected.has(name) ? "✓ " : "") + name;
        selectFile.setAttribute("aria-pressed", String(state.selected.has(name)));
        renderAttachments();
      });
      selectFile.setAttribute("aria-pressed", String(state.selected.has(name)));
      list.append(selectFile);
    }
    if (!state.files.length) list.append(node("p", "No files in this workspace yet."));
    dialog("Attach files", node("p", "Files are stored in this workspace. Select which files the next plan may use."),
      button("Upload from this device", () => { closeDialog(); el("file-input").click(); }, "primary"), list);
  });
}
function uploadName(filename) {
  const index = filename.lastIndexOf(".");
  if (index < 1) throw new Error("Choose a supported document or data file.");
  const stem = filename.slice(0, index).toLowerCase().replace(/[^a-z0-9_-]+/g, "-").replace(/^[-_]+|[-_]+$/g, "").slice(0, 48);
  return (stem || "file") + filename.slice(index).toLowerCase();
}
function fileBase64(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result).split(",")[1]);
    reader.onerror = () => reject(new Error("Couldn’t read the selected file."));
    reader.readAsDataURL(file);
  });
}
function uploadFiles(files) {
  return perform("Attaching files to this workspace…", async () => {
    for (const file of files) {
      if (file.size > 2000000) throw new Error(file.name + " exceeds the 2 MB size limit.");
      const result = await api("/api/files", {name: uploadName(file.name), content_base64: await fileBase64(file)});
      state.selected.add(result.name);
      renderAttachments();
    }
    if (files.length) mode("plan");
  });
}

function googleAvailable() {
  return !state.caps.mock_demo && (state.caps.execution === "google" || state.caps.connected_sources);
}
function changeConnection(connected) {
  closeDialog();
  return perform(connected ? "Waiting for Google authorization…" : "Disconnecting Google…", async () => {
    state.caps = await api("/api/google/" + (connected ? "connect" : "disconnect"), {});
    renderCapabilities();
    await showApps(true);
  });
}
async function showApps(inProgress = false) {
  const draw = async () => {
    const content = node("div");
    if (!googleAvailable()) {
      content.append(node("p", state.caps.mock_demo ? "This workspace is using an offline demonstration." :
        "Google Workspace isn’t configured for this workspace."));
      dialog("Connected apps", content);
      return;
    }
    const connected = state.caps.google_connected;
    content.append(node("p", connected ? "Google Workspace is connected. You choose which sources and actions to use." :
      "Google Workspace is available. Connecting opens Google authorization for the configured test account."));
    const control = button(connected ? "Disconnect Google" : "Connect Google", () => changeConnection(!connected),
      connected ? "secondary" : "primary");
    if (!connected || !isDynamic()) {
      dialog("Connected apps", content, control);
      return;
    }
    const {sources} = await api("/api/google/sources");
    const list = node("nav");
    list.append(button("Find a Google Drive file", () => googleSearch(false)));
    if (has("write-selected-sheet")) list.append(button("Reserve an empty spreadsheet row", () => attachGoogle("sheet-target", "")));
    list.append(button("Select Calendar availability", () => attachGoogle("calendar", "")));
    if (state.caps.gmail_enabled) list.append(button("Find a Gmail message or attachment", () => googleSearch(true)));
    const attached = node("ul");
    for (const source of sources) attached.append(node("li", source.alias.replace(/^google-selected-/, "") + " · " +
      ({"sheet-target": "Reserved row", docs: "Google Docs", drive: "Drive file", gmail: "Gmail message",
        sheets: "Spreadsheet", calendar: "Calendar availability"}[source.kind] || "Connected source")));
    dialog("Connected apps", content, list, node("h3", "Selected sources"),
      sources.length ? attached : node("p", "No connected sources selected yet."), control);
  };
  if (inProgress) return draw();
  return perform("Checking app connections…", draw);
}
function googleSearch(mail) {
  simpleForm(mail ? "Find Gmail messages" : "Find Google Drive files", mail ?
    "Search only the configured Gmail account." : "Search files available to this workspace through Google’s per-file grants.",
    [["query", mail ? "Gmail search" : "File name", {max: 100}]], "Search", ({query}) => {
      closeDialog();
      return perform(mail ? "Looking for messages…" : "Looking for Drive files…", async () => {
        const found = await api(mail ? "/api/gmail/search" : "/api/google/search", {query});
        const items = node("nav");
        if (mail) {
          for (const item of found.messages) items.append(button("Message " + item.id, () => gmailOptions(item.id)));
        } else {
          for (const item of found.files) {
            const type = item.mimeType === "application/vnd.google-apps.document" ? "docs" :
              item.mimeType === "application/vnd.google-apps.spreadsheet" ? "sheets" :
              ["text/plain", "text/markdown", "text/csv", "application/json"].includes(item.mimeType) ? "drive" : null;
            if (type) items.append(button(item.name || "Drive file", () => driveOptions(type, item)));
          }
        }
        dialog(mail ? "Gmail results" : "Drive results", items.childElementCount ? items : node("p", "No supported matches found."),
          ...(found.more ? [node("p", "Refine your search to see other matches.")] : []));
      });
    });
}
function driveOptions(kind, item) {
  const actions = node("nav");
  actions.append(button("Use as a source", () => attachGoogle(kind, item.id, item.name)));
  if (kind === "docs") actions.append(button("Import PDF or Word copy", () =>
    importGoogle({kind: "docs", id: item.id}, "google-document.pdf")));
  if (kind === "sheets" && has("write-selected-sheet"))
    actions.append(button("Reserve an empty row", () => attachGoogle("sheet-target", item.id, item.name)));
  dialog("Choose a Drive action", node("p", item.name || "Selected Drive file"), actions);
}
function gmailOptions(id) {
  dialog("Choose a Gmail action",
    button("Use plain-text message as a source", () => attachGoogle("gmail", id, "Selected message")),
    button("List attachments", () => {
      closeDialog();
      return perform("Checking the selected message…", async () => {
        const {attachments} = await api("/api/gmail/attachments", {message: id});
        const list = node("nav");
        for (const item of attachments) list.append(button(item.name || "Attachment", () =>
          importGoogle({kind: "gmail-attachment", id, attachment: item.id}, item.name)));
        dialog("Message attachments", attachments.length ? list : node("p", "No attachments found."));
      });
    }));
}
async function importFile(name, selection) {
  const result = await api("/api/google/import", {name: uploadName(name), selection});
  state.selected.add(result.name);
  renderAttachments();
  mode("plan");
}
function importGoogle(selection, suggested) {
  let value = "google-attachment.txt";
  try { value = uploadName(suggested); } catch {}
  simpleForm("Import to this workspace", "Only the selected file or export is read. The copy is saved locally for a plan.",
    [["name", "Local file name", {value, max: 55}]], "Import file", ({name}) => {
      closeDialog();
      return perform("Importing the selected file…", () => importFile(name, selection));
    });
}
function attachGoogle(kind, id, title = "") {
  const fields = [["alias", "Source name", {placeholder: "quarterly-report", max: 31}]];
  if (!id && kind !== "calendar") fields.unshift(["file", "Google file ID", {max: 180}]);
  if (kind === "sheets" || kind === "sheet-target") fields.push(["range", "Spreadsheet range", {
    placeholder: kind === "sheet-target" ? "Sheet1!A12:C12" : "Sheet1!A1:D20", max: 80,
  }]);
  if (kind === "calendar") {
    fields.push(["start", "Start time with time zone", {placeholder: "2026-12-18T10:00:00+05:30", max: 35}],
      ["end", "End time with time zone", {placeholder: "2026-12-18T11:00:00+05:30", max: 35}]);
  }
  const form = simpleForm(kind === "sheet-target" ? "Reserve an empty row" : "Select an app source",
    kind === "sheet-target" ? "The row must be empty, owned by the configured account, and under your exclusive control. This step checks it without writing." :
    title || "Select the exact source before asking the agent to use it.",
    fields, kind === "sheet-target" ? "Check row" : "Select source", (data) => {
      const alias = data.alias.trim().toLowerCase();
      if (!/^[a-z][a-z0-9-]{0,30}$/.test(alias)) return form.elements.alias.reportValidity();
      const selection = kind === "calendar" ? {kind, start: data.start, end: data.end} :
        {kind, id: id || data.file, ...(data.range ? {range: data.range} : {})};
      if (kind === "sheet-target") selection.exclusive_writer = data.control === "yes";
      closeDialog();
      return perform("Checking source access…", async () => {
        await api("/api/google/sources", {alias: "google-selected-" + alias, selection});
        mode("plan");
        await showApps(true);
      });
    });
  form.elements.alias.pattern = "[a-zA-Z][a-zA-Z0-9-]{0,30}";
  if (kind === "sheet-target") {
    const check = node("input");
    check.type = "checkbox";
    check.name = "control";
    check.value = "yes";
    check.required = true;
    const row = node("label", "", "check");
    row.append(check, node("span", "I have exclusive control of this row."));
    form.insertBefore(row, form.querySelector('button[type="submit"]'));
  }
}

el("close-dialog").addEventListener("click", closeDialog);
el("close-sidebar").addEventListener("click", () => toggleSidebar());
el("new-chat").addEventListener("click", newChat);
el("app-rail").addEventListener("click", () => { toggleSidebar(); showApps(); });
el("apps").addEventListener("click", () => showApps());
el("menu-toggle").addEventListener("click", () => toggleSidebar(!el("sidebar").classList.contains("open")));
el("attach").addEventListener("click", showFiles);
el("toolbox").addEventListener("click", toolMenu);
el("approve").addEventListener("click", approve);
el("compose-mode").addEventListener("change", () => mode(el("compose-mode").value));
el("file-input").addEventListener("change", (event) => {
  const files = [...event.target.files];
  event.target.value = "";
  uploadFiles(files);
});
el("goal-form").addEventListener("submit", (event) => {
  event.preventDefault();
  if (state.busy) return;
  const value = el("goal").value.trim();
  if (!value) { el("goal").focus(); return; }
  if (state.caps.conversation && el("compose-mode").value === "chat") reviewMessage(value);
  else reviewPlan(value, true);
});
el("goal").addEventListener("keydown", (event) => {
  if (event.key === "Enter" && (event.ctrlKey || event.metaKey) && !event.isComposing) el("goal-form").requestSubmit();
});

perform("Opening workspace…", async () => {
  state.caps = await api("/api/capabilities");
  if (isDynamic()) {
    state.tools = (await api("/api/tools")).tools;
    await loadHistory();
  }
  if (state.caps.conversation) {
    const stored = Array.isArray(storage.history) ? storage.history : [];
    const {conversations} = await api("/api/conversations");
    state.history = conversations.map((entry) => ({...entry, run: stored.find((item) => item?.id === entry.id)?.run || null}));
  }
  renderCapabilities();
  mode("chat");
  if (state.history.some((entry) => entry.id === storage.active)) {
    const conversation = await api("/api/conversation/" + storage.active).catch(() => null);
    if (conversation) rememberConversation(conversation);
  }
  const savedId = state.history.find((item) => item.id === state.active)?.run || storage.run;
  if (validId(savedId)) state.run = await api("/api/run/" + savedId).catch(() => null);
  renderRun();
  renderChat();
  persist();
});
