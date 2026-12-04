const element = (id) => document.getElementById(id);
let run;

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
  "provider-outcome-unknown": "Write response lost",
  "advance-finished": "Execution pass finished",
  "plan-preview": "Plan created",
  "write-preview": "Exact writes prepared",
  "exact-simulated-write-grant": "Simulated writes approved",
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
  localStorage.setItem("workspace-agent-run", record.id);
  element("run").hidden = false;
  const calls = record.events.filter((event) => event.event === "charged");
  const writes = calls.filter((event) => event.role === "mutation").length;
  element("budget").textContent =
    `${record.remaining} calls remaining · ${writes} writes attempted · ${calls.length - writes} verification reads`;
  const verified = record.steps.filter((step) => step.status === "verified").length;
  element("summary").textContent = `${verified} of ${record.steps.length} simulated outputs verified · ${record.planner === "model-catalog" ? "Model-assisted route" : "Offline route"}`;
  element("steps").replaceChildren(...record.steps.map((step) => {
    const dependencies = step.needs.length ? ` ï¿½ Depends on ${step.needs.join(", ")}` : "";
    const fields = Object.values(step.sources || {}).flat();
    const requiredFields = fields.length ? ` · Checks ${fields.join(", ")}` : "";
    return line(step.app, (statuses[step.status] || step.status) + dependencies + requiredFields, step.status);
  }));
  element("writes").textContent = JSON.stringify(record.proposed, null, 2);
  element("events").replaceChildren(...record.events.map((event) => line(
    eventNames[event.event] || event.event,
    [event.role, event.target, event.revision !== undefined ? `revision ${event.revision}` : ""]
      .filter(Boolean).join(" ï¿½ "),
    event.event,
  )));
  element("approve").hidden = Boolean(record.approved);
  element("advance").hidden = !record.approved;
  element("interrupt").hidden = !record.approved || record.steps.some((step) => step.dispatched);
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
    render(data);
  } catch (error) {
    element("notice").textContent = error.message;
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
const previous = localStorage.getItem("workspace-agent-run");
if (previous) request(`/api/run/${encodeURIComponent(previous)}`);

fetch("/api/capabilities")
  .then((response) => {
    if (!response.ok) throw new Error("Connection status unavailable");
    return response.json();
  })
  .then((state) => {
    const planning = state.planning === "configured-model" ? "Configured model planner" : "Offline planner";
    element("connections").textContent = `${planning} · Google accounts disconnected`;
  })
  .catch(() => { element("connections").textContent = "Connection status unavailable"; });
