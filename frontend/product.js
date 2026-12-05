const element = (id) => document.getElementById(id);
let run;
let capabilities;

const statuses = {
  pending: "Pending",
  verified: "Verified by read-back",
  uncertain: "Outcome unresolved",
  blocked: "Waiting for verified dependencies",
  "approval-stale": "Source changed since approval",
  "source-unverified": "Source evidence unavailable",
  "budget-blocked": "Insufficient call budget",
};

const eventNames = {
  charged: "Call charged",
  "provider-acknowledgment": "Provider acknowledged write",
  verified: "Read-back verified",
  "needs-intervention": "Evidence insufficient",
  "simulated-interruption": "Interrupted after write",
  "paused-after-dispatch": "Mock paused before acknowledgment was recorded",
  "provider-outcome-unknown": "Write response lost",
  "advance-finished": "Execution pass finished",
  "plan-preview": "Plan created",
  "write-preview": "Exact writes prepared",
  "exact-simulated-write-grant": "Simulated writes approved",
  "exact-google-write-grant": "Google writes approved",
};

function line(title, detail, state) {
  const row = document.createElement("li");
  const name = document.createElement("strong");
  const explanation = document.createElement("span");
  name.textContent = title;
  explanation.textContent = detail;
  row.append(name, explanation);
  if (state) row.dataset.state = state;
  return row;
}

function render(record) {
  run = record;
  localStorage.setItem("workspace-agent-run-" + (capabilities?.mock_demo ? "google-mock" : record.mode), record.id);
  element("run").hidden = false;
  const calls = record.events.filter((event) => event.event === "charged");
  const writes = calls.filter((event) => event.role === "mutation").length;
  element("budget").textContent =
    `${record.remaining} calls remaining · ${writes} writes attempted · ${calls.length - writes} verification reads`;
  const verified = record.steps.filter((step) => step.status === "verified").length;
  const recovered = record.steps.filter((step) => step.status === "verified" && step.recovered).length;
  const provider = capabilities?.mock_demo ? "mock Google" : record.mode === "google" ? "Google" : "simulated";
  element("summary").textContent = `${verified} of ${record.steps.length} ${provider} outputs verified · ${recovered} recovered · ${record.planner === "model-catalog" ? "LLM-assisted catalog route" : "Deterministic offline route"}`;
  const intervention = record.steps.some((step) => ["uncertain", "blocked", "approval-stale", "source-unverified"].includes(step.status));
  element("intervention").hidden = !intervention;
  element("intervention").textContent = "Review the evidence timeline. Resume checks saved intents without repeating an ambiguous write. Changed approved inputs or occupied resources require review.";
  element("steps").replaceChildren(...record.steps.map((step) => {
    const dependencies = step.needs.length ? ` · Depends on ${step.needs.join(", ")}` : "";
    const fields = step.fields;
    const requiredFields = fields.length ? ` · Checks ${fields.join(", ")}` : "";
    return line(step.app, (step.status === "verified" && step.recovered ? "Recovered by read-back" : statuses[step.status] || step.status) + dependencies + requiredFields, step.status);
  }));
  element("writes").textContent = JSON.stringify(record.proposed, null, 2);
  element("events").replaceChildren(...record.events.map((event) => line(
    eventNames[event.event] || event.event,
    [event.role, event.task, event.reason].filter(Boolean).join(" · "),
    event.event,
  )));
  element("approve").hidden = Boolean(record.approved);
  element("advance").hidden = !record.approved;
  element("approve").textContent = provider === "Google" ? "Approve exact Google writes" : "Approve simulated writes";
  element("interrupt").hidden = provider === "Google" || !record.approved || record.steps.some((step) => step.dispatched);
}

function showCapabilities(state) {
  capabilities = state;
  const google = state.execution === "google" && !state.mock_demo;
  element("mode").textContent = google ? "Google Workspace" : state.mock_demo ? "Mock Google demonstration" : "Local simulator";
  const planning = state.planning === "configured-model" ? "Hosted LLM-assisted catalog planning" : "Deterministic offline planning";
  element("connections").textContent = `${planning} · ${google ? state.google_connected ? "Google connected" : "Google disconnected" : state.mock_demo ? "Offline synthetic provider" : "Simulated applications"}`;
  element("connect").hidden = !google || state.google_connected;
  element("disconnect").hidden = !google || !state.google_connected;
}

async function request(path, body) {
  const buttons = [...document.querySelectorAll("button")];
  buttons.forEach((button) => { button.disabled = true; });
  element("notice").textContent = "";
  try {
    const response = await fetch(path, body ? {
      method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body),
    } : {});
    const data = await response.json();
    if (!response.ok) throw new Error(data.error);
    if ("execution" in data) showCapabilities(data);
    else render(data);
  } catch (error) {
    element("notice").textContent = error.message;
    fetch("/api/capabilities").then((response) => response.ok ? response.json() : null)
      .then((state) => { if (state) showCapabilities(state); }).catch(() => {});
  } finally {
    buttons.forEach((button) => { button.disabled = false; });
  }
}

element("goal-form").addEventListener("submit", (event) => {
  event.preventDefault();
  request("/api/preview", {goal: element("goal").value});
});
element("approve").addEventListener("click", () => request("/api/approve", {id: run.id, writes: run.proposed}));
element("advance").addEventListener("click", () => request("/api/advance", {id: run.id}));
element("interrupt").addEventListener("click", () => request("/api/advance", {id: run.id, interrupt: true}));
element("connect").addEventListener("click", () => request("/api/google/connect", {}));
element("disconnect").addEventListener("click", () => request("/api/google/disconnect", {}));

fetch("/api/capabilities")
  .then((response) => {
    if (!response.ok) throw new Error("Connection status unavailable");
    return response.json();
  })
  .then((state) => {
    showCapabilities(state);
    if (capabilities.execution === "google") {
      element("goal").value = "Summarize the quarterly report in a spreadsheet and schedule a Calendar event.";
    }
    const previous = localStorage.getItem("workspace-agent-run-" + (state.mock_demo ? "google-mock" : state.execution)) ||
      (state.execution === "simulated" && localStorage.getItem("workspace-agent-run"));
    if (previous) request(`/api/run/${encodeURIComponent(previous)}`);
  })
  .catch(() => { element("connections").textContent = "Connection status unavailable"; });
