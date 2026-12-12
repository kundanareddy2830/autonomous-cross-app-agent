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
  "needs-approval": "Awaiting exact stage approval",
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
  "model-plan-validated": "Structured model plan validated",
  "exact-simulated-write-grant": "Simulated writes approved",
  "exact-google-write-grant": "Google writes approved",
  "revalidation-started": "Rechecking workflow evidence",
  "scope-revalidated": "Rechecked fields available to dependent tasks",
  "stage-approval-invalidated": "Source changed. Previous stage approval no longer applies.",
  "connected-dependency-repaired": "Dependent tasks now use the verified Google write result",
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
  element("resume-id").value = record.id;
  const hasExternal = Object.keys(record.external_actions || {}).length > 0;
  element("google-approval").hidden = !hasExternal;
  element("authorize-google").checked = false;
  element("send-approval").hidden = !Object.keys(record.external_actions || {}).some((id) => id.startsWith("send-gmail-draft:"));
  element("content-approval").hidden = !record.content_disclosures?.length;
  element("operator-approval").hidden = !Object.keys(record.operator_actions || {}).length;
  element("submission-approval").hidden = !Object.values(record.operator_actions || {}).some(action => action.input?.request);
  for (const name of ["send", "content", "operator", "submission"]) element("authorize-" + name).checked = false;
  const dynamic = record.planner === "dynamic-local";
  const horizon = dynamic || record.planner === "horizon-catalog";
  localStorage.setItem("workspace-agent-run-" + (dynamic ? "dynamic-local" : horizon ? "horizon" : capabilities?.mock_demo ? "google-mock" : record.mode), record.id);
  element("run").hidden = false;
  const calls = record.events.filter((event) => event.event === "charged");
  const writes = calls.filter((event) => event.role === "mutation").length;
  element("budget").textContent =
    `${record.remaining} calls remaining · ${writes} writes attempted · ${calls.length - writes} verification reads`;
  const verified = record.steps.filter((step) => step.status === "verified").length;
  const recovered = record.steps.filter((step) => step.status === "verified" && step.recovered).length;
  const provider = dynamic ? "local-file" : capabilities?.mock_demo ? "mock Google" : record.mode === "google" ? "Google" : "simulated";
  const preserved = record.steps.filter((step) => step.preserved).length;
  const graph = horizon ? ` · ${preserved} preserved this pass · Depth ${record.graph.depth} · ${record.graph.fan_out_nodes} branching, ${record.graph.fan_in_nodes} fan-in` : "";
  const route = dynamic ? "Validated model-generated DAG" : record.planner === "model-catalog" ? "LLM-assisted catalog route" : "Deterministic offline route";
  element("summary").textContent = `${verified} of ${record.steps.length} tasks verified · ${recovered} recovered · ${route}${graph}`;
  const intervention = record.steps.some((step) => ["uncertain", "approval-stale", "source-unverified", "budget-blocked"].includes(step.status));
  element("intervention").hidden = !intervention;
  element("intervention").textContent = "Review the evidence timeline. Resume checks saved intents without repeating an ambiguous write. Changed approved inputs or occupied resources require review.";
  element("steps").replaceChildren(...record.steps.map((step) => {
    const dependencies = step.needs.length ? ` · Depends on ${step.needs.join(", ")}` : "";
    const fields = step.fields;
    const requiredFields = fields.length ? ` · Checks ${fields.join(", ")}` : "";
    const title = horizon ? `${step.label} (${step.id}, ${step.app})` : step.app;
    return line(title, (step.status === "verified" && step.recovered ? "Recovered by read-back" : statuses[step.status] || step.status) + dependencies + requiredFields, step.status);
  }));
  element("unsupported").hidden = !record.unsupported?.length;
  element("unsupported").textContent = record.unsupported?.length ? "Unsupported · " + record.unsupported.join(" · ") : "";
  element("artifacts").replaceChildren(...(record.artifacts || []).map((item) => {
    const row = line(item.task, item.path);
    if (item.download) {
      const link = document.createElement("a");
      link.href = item.download;
      link.textContent = "Download verified file";
      row.append(link);
    }
    return row;
  }));
  const preview = dynamic ? record.writes : record.proposed;
  const hasDraft = Object.keys(preview).length > 0;
  element("action-list").replaceChildren(...(dynamic ? preview.map((action) => {
    const google = action.google_action;
    return line(action.title, google ? (google.range || google.target) : action.path);
  }) : []));
  const details = dynamic ? {writes: preview, content_disclosures: record.content_disclosures,
    operator_actions: record.operator_actions} : preview;
  element("writes").textContent = !hasDraft ? "No actions are awaiting approval." : JSON.stringify(details, null, 2);
  element("events").replaceChildren(...record.events.map((event) => line(
    eventNames[event.event] || event.event,
    [event.role, event.task, event.reason].filter(Boolean).join(" · "),
    event.event,
  )));
  element("approve").hidden = horizon ? !hasDraft : Boolean(record.approved);
  element("advance").hidden = !record.approved || (record.steps.length > 0 && verified === record.steps.length);
  element("approve").textContent = dynamic ? (hasExternal ? "Approve displayed local and Google actions" : "Approve exact local file actions") : provider === "Google" ? "Approve exact Google writes" : "Approve simulated writes";
  element("interrupt").hidden = provider === "Google" || capabilities?.connected_sources || !record.approved ||
    (horizon ? hasDraft || !record.steps.some((step) => !step.dispatched) : record.steps.some((step) => step.dispatched));
}

function showCapabilities(state) {
  capabilities = state;
  const google = (state.execution === "google" || state.connected_sources) && !state.mock_demo;
  const horizon = state.execution === "horizon";
  const dynamic = state.execution === "dynamic-local";
  element("mode").textContent = dynamic ? "Dynamic local workspace" : horizon ? "Offline long-horizon workflows" : google ? "Google Workspace" : state.mock_demo ? "Mock Google demonstration" : "Local simulator";
  const planning = dynamic ? (state.planning === "recorded-model" ? "Recorded model replies · allowlisted files only" : "Configured model · allowlisted files only") : state.planning === "configured-model" ? "Hosted LLM-assisted catalog planning" : "Deterministic offline planning";
  element("connections").textContent = dynamic ? planning + (state.connected_sources ? (state.google_connected ? " · Google source reads connected" : " · Google source reads disconnected") : "") : `${planning} · ${google ? state.google_connected ? "Google connected" : "Google disconnected" : state.mock_demo ? "Offline synthetic provider" : "Simulated applications"}`;
  element("connect").hidden = !google || state.google_connected;
  element("disconnect").hidden = !google || !state.google_connected;
  element("workflow-family").hidden = !horizon;
  element("family-label").hidden = !horizon;
}

async function request(path, body) {
  const buttons = [...document.querySelectorAll("button")];
  buttons.forEach((button) => { button.disabled = true; });
  element("notice").textContent = path === "/api/preview" ? "Preparing workflow…" :
    path === "/api/advance" ? "Running and verifying actions…" : "Working…";
  try {
    const response = await fetch(path, body ? {
      method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body),
    } : {});
    const data = await response.json();
    if (!response.ok) throw new Error(data.error);
    element("notice").textContent = "";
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
element("approve").addEventListener("click", () => request("/api/approve", run.planner === "dynamic-local"
  ? {id: run.id, digest: run.approval_digest, authorize_google: element("authorize-google").checked,
    authorize_send: element("authorize-send").checked, authorize_content: element("authorize-content").checked,
    authorize_operator: element("authorize-operator").checked,
    authorize_submission: element("authorize-submission").checked} : {id: run.id, writes: run.proposed}));
element("resume-form").addEventListener("submit", (event) => {
  event.preventDefault();
  request("/api/run/" + encodeURIComponent(element("resume-id").value));
});
element("advance").addEventListener("click", () => request("/api/advance", {id: run.id}));
element("interrupt").addEventListener("click", () => request("/api/advance", {id: run.id, interrupt: true}));
element("connect").addEventListener("click", () => request("/api/google/connect", {}));
element("disconnect").addEventListener("click", () => request("/api/google/disconnect", {}));
const examples = {
  coordination: "Coordinate the portal launch with the project coordination workflow.",
  inventory: "Prepare the inventory replenishment workflow and warehouse handoff.",
  onboarding: "Organize the onboarding workflow for the incoming analyst.",
  reporting: "Prepare the business reporting workflow for the quarterly review.",
};
element("workflow-family").addEventListener("change", () => {
  element("goal").value = examples[element("workflow-family").value];
});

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
    if (capabilities.execution === "horizon") element("goal").value = examples.coordination;
    if (capabilities.execution === "dynamic-local") element("goal").value = "";
    const previous = localStorage.getItem("workspace-agent-run-" + (state.mock_demo ? "google-mock" : state.execution)) ||
      (state.execution === "simulated" && localStorage.getItem("workspace-agent-run"));
    if (previous) request(`/api/run/${encodeURIComponent(previous)}`);
  })
  .catch(() => { element("connections").textContent = "Connection status unavailable"; });
