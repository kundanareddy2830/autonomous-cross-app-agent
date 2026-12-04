const element = (id) => document.getElementById(id);
let run;

function render(record) {
  run = record;
  localStorage.setItem("workspace-agent-run", record.id);
  element("run").hidden = false;
  element("budget").textContent = `${record.remaining} calls remaining`;
  element("steps").replaceChildren(...record.steps.map((step) => {
    const row = document.createElement("li");
    const dependencies = step.needs.length ? ` (after ${step.needs.join(", ")})` : "";
    row.textContent = `${step.app}${dependencies} — ${step.status}`;
    return row;
  }));
  element("writes").textContent = JSON.stringify(record.proposed, null, 2);
  element("events").textContent = record.events.map((event) => JSON.stringify(event)).join("\n");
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
