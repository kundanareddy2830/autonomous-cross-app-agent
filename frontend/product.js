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

const SVG_NS = "http://www.w3.org/2000/svg";
const ICON_PATHS = {
  sparkle: ["M12 3l2.2 5.8L20 11l-5.8 2.2L12 19l-2.2-5.8L4 11l5.8-2.2L12 3z"],
  plan: ["M9 5H7a2 2 0 00-2 2v12a2 2 0 002 2h10a2 2 0 002-2V7a2 2 0 00-2-2h-2", "M9 5a2 2 0 002 2h2a2 2 0 002-2M9 5a2 2 0 012-2h2a2 2 0 012 2", "M9 12l2 2 4-4"],
  chat: ["M21 15a2 2 0 01-2 2H7l-4 4V5a2 2 0 012-2h14a2 2 0 012 2z"],
  file: ["M14 2H6a2 2 0 00-2 2v16a2 2 0 002 2h12a2 2 0 002-2V8z", "M14 2v6h6"],
  folder: ["M22 19a2 2 0 01-2 2H4a2 2 0 01-2-2V5a2 2 0 012-2h5l2 3h9a2 2 0 012 2z"],
  search: ["M11 19a8 8 0 100-16 8 8 0 000 16z", "M21 21l-4.35-4.35"],
  globe: ["M12 22a10 10 0 100-20 10 10 0 000 20z", "M2 12h20", "M12 2a15.3 15.3 0 014 10 15.3 15.3 0 01-4 10 15.3 15.3 0 01-4-10 15.3 15.3 0 014-10z"],
  browser: ["M3 5a2 2 0 012-2h14a2 2 0 012 2v14a2 2 0 01-2 2H5a2 2 0 01-2-2V5z", "M3 9h18", "M7 6h.01M10 6h.01"],
  windows: ["M3 4h8v7H3zM13 4h8v7h-8zM3 13h8v7H3zM13 13h8v7h-8z"],
  notepad: ["M14 2H6a2 2 0 00-2 2v16a2 2 0 002 2h12a2 2 0 002-2V8z", "M14 2v6h6", "M8 13h8M8 17h6"],
  drive: ["M12 3L4 17l3.5 4h9L20 17 12 3z", "M8.5 11h7", "M6.5 17h11"],
  docs: ["M14 2H6a2 2 0 00-2 2v16a2 2 0 002 2h12a2 2 0 002-2V8z", "M14 2v6h6", "M8 13h8M8 17h5"],
  sheets: ["M3 3h18v18H3z", "M3 9h18M3 15h18M9 3v18"],
  gmail: ["M4 4h16c1.1 0 2 .9 2 2v12c0 1.1-.9 2-2 2H4c-1.1 0-2-.9-2-2V6c0-1.1.9-2 2-2z", "M22 6l-10 7L2 6"],
  calendar: ["M3 6a2 2 0 012-2h14a2 2 0 012 2v14a2 2 0 01-2 2H5a2 2 0 01-2-2V6z", "M16 2v4M8 2v4M3 10h18"],
  shield: ["M12 2l7 4v5c0 5-3.5 9-7 11-3.5-2-7-6-7-11V6l7-4z", "M9.5 12l2 2 3.5-4"],
  check: ["M20 6L9 17l-5-5"],
  alert: ["M10.29 3.86L1.82 18a2 2 0 001.71 3h16.94a2 2 0 001.71-3L13.71 3.86a2 2 0 00-3.42 0z", "M12 9v4M12 17h.01"],
  pause: ["M6 4h4v16H6zM14 4h4v16h-4z"],
  play: ["M5 3l14 9-14 9V3z"],
  refresh: ["M23 4v6h-6", "M1 20v-6h6", "M3.51 9a9 9 0 0114.85-3.36L23 10M1 14l4.64 4.36A9 9 0 0020.49 15"],
  replan: ["M11 4H4a2 2 0 00-2 2v14a2 2 0 002 2h14a2 2 0 002-2v-7", "M18.5 2.5a2.121 2.121 0 013 3L12 15l-4 1 1-4 9.5-9.5z"],
  copy: ["M9 9h13v13H9z", "M5 15H4a2 2 0 01-2-2V4a2 2 0 012-2h9a2 2 0 012 2v1"],
  download: ["M21 15v4a2 2 0 01-2 2H5a2 2 0 01-2-2v-4", "M7 10l5 5 5-5", "M12 15V3"],
  eye: ["M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z", "M12 15a3 3 0 100-6 3 3 0 000 6z"],
  chevron: ["M6 9l6 6 6-6"],
  close: ["M18 6L6 18M6 6l12 12"],
  apps: ["M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z"],
  image: ["M3 5a2 2 0 012-2h14a2 2 0 012 2v14a2 2 0 01-2 2H5a2 2 0 01-2-2V5z", "M8.5 10a1.5 1.5 0 100-3 1.5 1.5 0 000 3z", "M21 15l-5-5L5 21"],
  plus: ["M12 5v14M5 12h14"],
  "arrow-right": ["M5 12h14", "M13 5l7 7-7 7"],
};

function svgIcon(name, size = 16, className = "") {
  const svg = document.createElementNS(SVG_NS, "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("width", String(size));
  svg.setAttribute("height", String(size));
  svg.setAttribute("fill", "none");
  svg.setAttribute("stroke", "currentColor");
  svg.setAttribute("stroke-width", "1.9");
  svg.setAttribute("stroke-linecap", "round");
  svg.setAttribute("stroke-linejoin", "round");
  svg.setAttribute("aria-hidden", "true");
  if (className) svg.setAttribute("class", className);
  for (const d of ICON_PATHS[name] || ICON_PATHS.file) {
    const path = document.createElementNS(SVG_NS, "path");
    path.setAttribute("d", d);
    svg.append(path);
  }
  return svg;
}

function appIconName(app) {
  if (!app) return "plan";
  if (app.includes("gmail")) return "gmail";
  if (app.includes("calendar")) return "calendar";
  if (app.includes("sheet")) return "sheets";
  if (app.includes("drive")) return "drive";
  if (app.includes("docs")) return "docs";
  if (app.includes("browser")) return "browser";
  if (app === "search-web") return "search";
  if (app === "extract-website") return "globe";
  if (app === "windows-notepad") return "notepad";
  if (app === "windows-screenshot") return "image";
  if (app === "windows-application") return "windows";
  if (app === "managed-file") return "folder";
  if (app === "ai-synthesize") return "sparkle";
  return "file";
}

function fileIconName(filename) {
  const ext = (filename || "").split(".").pop()?.toLowerCase();
  if (ext === "xlsx" || ext === "csv") return "sheets";
  if (ext === "png") return "image";
  if (ext === "docx" || ext === "md" || ext === "txt") return "docs";
  return "file";
}

function fileTypeLabel(filename, app) {
  if (app === "managed-file") return "Managed file result";
  if (app === "browser-workflow") return "Browser observation";
  if (app === "search-web") return "Web search results";
  if (app === "extract-website") return "Extracted webpage text";
  if (app === "windows-application" || app === "windows-notepad") return "Application observation";
  const ext = (filename || "").split(".").pop()?.toLowerCase();
  return ({
    pdf: "PDF document",
    docx: "Word document",
    xlsx: "Excel workbook",
    pptx: "PowerPoint deck",
    csv: "CSV spreadsheet",
    md: "Markdown report",
    txt: "Text document",
    png: "Window screenshot",
    bin: "Downloaded file",
  }[ext] || "Verified artifact");
}

const validId = (value) => typeof value === "string" && /^[a-f0-9]{32}$/.test(value);
const storageKey = "workspace-assistant-ui-v1";
const themeKey = "workspace-assistant-theme-v1";
const sidebarKey = "workspace-assistant-sidebar-v1";
const sidebarStorageKey = () => accountSession.profile ? sidebarKey + ":" + accountSession.profile.workspace : sidebarKey;

const uiStorageKey = () => accountSession.profile ? storageKey + ":" + accountSession.profile.workspace : storageKey;
function readUiStorage() {
  try { return JSON.parse(localStorage.getItem(uiStorageKey())) || {}; } catch { return {}; }
}
let storage = readUiStorage();

const state = {
  caps: {}, tools: [], files: [], selected: new Set(), chats: [], turns: [], extra: [],
  history: [],
  active: null, run: null, busy: false,
  expandedSteps: new Set(),
  stepView: "list",
  filter: "",
};

const examples = [
  ["Reporting", "Prepare the business reporting workflow for the quarterly review."],
  ["Inventory", "Prepare the inventory replenishment workflow and warehouse handoff."],
  ["Coordination", "Coordinate the portal launch with the project coordination workflow."],
];

const statuses = {
  pending: "Waiting to run",
  verified: "Verified",
  uncertain: "Needs attention",
  blocked: "Waiting for earlier work",
  "approval-stale": "Approval expired",
  "source-unverified": "Couldn’t verify the source",
  "retrieval-failed": "Couldn’t retrieve the source",
  "budget-blocked": "Execution limit reached",
  "needs-approval": "Needs approval",
};

const operations = {
  "managed-file": "Manage files",
  "windows-application": "Use a Windows app",
  "windows-notepad": "Use Notepad",
  "windows-screenshot": "Capture the Notepad window",
  "browser-workflow": "Use the browser",
  "browser-download": "Download from the browser",
  "search-web": "Search the web",
  "extract-website": "Read a website",
  "send-gmail-draft": "Send email",
  "create-gmail-draft": "Create email draft",
  "write-google-sheet": "Update spreadsheet",
  "write-selected-sheet": "Update selected row",
  "insert-google-event": "Create calendar event",
  "create-calendar-event": "Create calendar event",
  "upload-drive-binary": "Upload to Google Drive",
  "upload-drive-text": "Upload to Google Drive",
  sheets: "Update spreadsheet",
  calendar: "Create calendar event",
  "gmail-draft": "Create email draft",
  "ai-synthesize": "Draft analysis with model",
  "write-txt": "Create text file",
  "write-docx": "Create Word document",
  "write-pdf": "Create PDF document",
  "write-xlsx": "Create Excel workbook",
  "write-pptx": "Create PowerPoint slides",
  "write-report": "Assemble Markdown report",
  "write-checklist": "Create action checklist",
  "write-outline": "Create slide outline",
  "profile-csv": "Profile CSV columns",
  "export-csv": "Normalize CSV table",
  "extract-text": "Extract key lines",
  "read-google-drive": "Read Google Drive source",
  "read-google-sheet": "Read Google Sheet range",
  "read-google-calendar": "Read Google Calendar",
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
  try {
    localStorage.setItem(uiStorageKey(), JSON.stringify({
      history: [...links].slice(-50).map(([id, run]) => ({id, run})),
      active: state.active,
      run: state.run?.id || null,
    }));
  } catch {}
};

const scrollEnd = () => requestAnimationFrame(() => {
  const area = el("scroll-area");
  if (!area) return;
  if (!state.turns.length && !state.extra.length && !state.run) {
    area.scrollTop = 0;
  } else {
    area.scrollTop = area.scrollHeight;
  }
});

/* Toast Notifications & Theme Management */
function toast(text, icon = "check") {
  const host = el("toasts");
  if (!host || !text) return;
  const item = node("div", "", "toast");
  item.append(svgIcon(icon, 15), node("span", text));
  host.append(item);
  setTimeout(() => { item.remove(); }, 3200);
}

const darkMedia = window.matchMedia ? window.matchMedia("(prefers-color-scheme: dark)") : null;
function applyTheme(choice, notify = false) {
  const theme = ["light", "dark", "system"].includes(choice) ? choice : "light";
  document.documentElement.dataset.theme = theme;
  document.documentElement.classList.toggle("system-dark", theme === "system" && Boolean(darkMedia?.matches));
  if (!accountSession.profile) { try { localStorage.setItem(themeKey, theme); } catch {} }
  document.querySelectorAll(".theme-option").forEach((btn) => {
    btn.setAttribute("aria-pressed", String(btn.dataset.themeChoice === theme));
  });
  if (notify) {
    updateAccountTheme(theme);
    toast("Theme: " + theme.replace(/^./, (c) => c.toUpperCase()));
  }
}

function initTheme() {
  let saved = "light";
  try {
    saved = localStorage.getItem(themeKey) || "light";
  } catch {}
  applyTheme(saved);
  darkMedia?.addEventListener("change", () => {
    if (document.documentElement.dataset.theme === "system") applyTheme("system");
  });
  document.querySelectorAll(".theme-option").forEach((btn) => {
    btn.addEventListener("click", () => applyTheme(btn.dataset.themeChoice, true));
  });
  el("theme-quick").addEventListener("click", () => {
    const current = document.documentElement.dataset.theme;
    const isDark = current === "dark" || (current === "system" && darkMedia?.matches);
    applyTheme(isDark ? "light" : "dark", true);
  });
}

/* Desktop & Mobile Sidebar Management */
function setDesktopCollapsed(collapsed) {
  el("shell").classList.toggle("sidebar-collapsed", collapsed);
  el("collapse-sidebar").setAttribute("aria-expanded", String(!collapsed));
  el("expand-sidebar").hidden = !collapsed;
  el("expand-sidebar").setAttribute("aria-expanded", String(!collapsed));
  try { localStorage.setItem(sidebarStorageKey(), collapsed ? "1" : "0"); } catch {}
}

function initSidebar() {
  try {
    if (localStorage.getItem(sidebarStorageKey()) === "1") setDesktopCollapsed(true);
  } catch {}
  el("collapse-sidebar").addEventListener("click", () => setDesktopCollapsed(true));
  el("expand-sidebar").addEventListener("click", () => setDesktopCollapsed(false));
  el("sidebar-backdrop").addEventListener("click", () => toggleSidebar(false));
}

function toggleSidebar(open = false) {
  el("sidebar").classList.toggle("open", open);
  el("menu-toggle").setAttribute("aria-expanded", String(open));
  el("sidebar-backdrop").hidden = !open;
}

/* Safe Inline & Block Markdown Renderer (strictly DOM + textContent, zero innerHTML) */
function renderInline(text) {
  const frag = document.createDocumentFragment();
  const pattern = /(`[^`\n]+`|\*\*[^*\n]+\*\*|\*[^*\n]+\*|\[[^\]\n]+\]\((https?:\/\/[^\s)]+)\))/g;
  let last = 0;
  let match;
  while ((match = pattern.exec(text)) !== null) {
    if (match.index > last) frag.append(document.createTextNode(text.slice(last, match.index)));
    const token = match[0];
    if (token.startsWith("`")) {
      frag.append(node("code", token.slice(1, -1)));
    } else if (token.startsWith("**")) {
      const strong = node("strong");
      strong.append(renderInline(token.slice(2, -2)));
      frag.append(strong);
    } else if (token.startsWith("*")) {
      const em = node("em");
      em.append(renderInline(token.slice(1, -1)));
      frag.append(em);
    } else if (token.startsWith("[")) {
      const closeBracket = token.indexOf("]");
      const label = token.slice(1, closeBracket);
      const href = token.slice(closeBracket + 2, -1);
      const anchor = node("a", label);
      anchor.href = href;
      anchor.target = "_blank";
      anchor.rel = "noopener noreferrer";
      frag.append(anchor);
    }
    last = pattern.lastIndex;
  }
  if (last < text.length) frag.append(document.createTextNode(text.slice(last)));
  return frag;
}

function copyText(text, btn) {
  if (!navigator.clipboard) return;
  navigator.clipboard.writeText(text).then(() => {
    const target = btn.querySelector(".copy-label") || btn;
    const prev = target.textContent;
    target.textContent = "Copied";
    btn.classList.add("is-copied");
    toast("Copied to clipboard", "copy");
    setTimeout(() => {
      target.textContent = prev;
      btn.classList.remove("is-copied");
    }, 1500);
  }).catch(() => {});
}

function updateJumpButton() {
  const area = el("scroll-area");
  const jump = el("jump-bottom");
  if (!area || !jump) return;
  const distFromBottom = area.scrollHeight - area.scrollTop - area.clientHeight;
  jump.hidden = area.scrollHeight <= area.clientHeight + 80 || distFromBottom < 140;
}

function exportChat() {
  const messages = [...state.turns, ...state.extra];
  if (!messages.length) {
    toast("No messages to export yet", "alert");
    return;
  }
  const title = el("thread-title").textContent || "Workspace Conversation";
  const md = [
    `# ${title}`,
    "",
    ...messages.flatMap((m) => [
      `## ${m.role === "user" ? "You" : "Workspace Agent"}`,
      "",
      m.text,
      "",
    ]),
  ].join("\n");
  const slug = title.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "").slice(0, 48) || "conversation";
  const url = URL.createObjectURL(new Blob([md], {type: "text/markdown;charset=utf-8"}));
  const link = node("a");
  link.href = url;
  link.download = `${slug}.md`;
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
  toast("Exported conversation (.md)", "download");
}

function showHelp() {
  const flow = node("div", "", "help-flow");
  [
    ["1. Plan & Preview", "Complex requests build an explicit multi-step workflow plan before touching files or apps."],
    ["2. Review & Approve", "Sensitive actions, external writes, and model data disclosures pause for your approval."],
    ["3. Verify & Recover", "Outputs are independently checked against workspace receipts; verified steps stay safe."],
  ].forEach(([head, desc]) => {
    const card = node("div", "", "help-step");
    card.append(node("strong", head), node("small", desc));
    flow.append(card);
  });

  const shortcuts = node("div", "", "shortcuts-list");
  [
    ["Quick command palette", "Ctrl+K"],
    ["Send or review message", "Enter"],
    ["Insert new line in message", "Shift+Enter"],
    ["Open this guide", "?"],
    ["Close dialog or sidebar", "Esc"],
  ].forEach(([label, keys]) => {
    const row = node("div", "", "shortcut-row");
    row.append(node("span", label), node("kbd", keys));
    shortcuts.append(row);
  });

  dialog("Workspace guide & shortcuts",
    node("h3", "How Enhanced PPAE works"),
    flow,
    node("h3", "Keyboard shortcuts"),
    shortcuts);
}

function buildCodeBlock(lang, codeText) {
  const wrap = node("div", "", "md-code-block");
  const header = node("div", "", "md-code-header");
  header.append(node("span", lang || "code"));
  const copyBtn = button("Copy", () => copyText(codeText, copyBtn), "quiet compact");
  header.append(copyBtn);
  const pre = node("pre");
  pre.append(node("code", codeText));
  wrap.append(header, pre);
  return wrap;
}

function parseTableCells(line) {
  return line.trim().replace(/^\|/, "").replace(/\|$/, "").split("|").map((c) => c.trim());
}

function renderMarkdown(rawText) {
  const root = node("div", "", "md");
  const lines = String(rawText || "").replace(/\r\n?/g, "\n").split("\n");
  let i = 0;

  while (i < lines.length) {
    const line = lines[i];

    // Skip blank lines
    if (!line.trim()) { i++; continue; }

    // Fenced code block
    const fence = line.match(/^```([A-Za-z0-9_-]*)\s*$/);
    if (fence) {
      const lang = fence[1];
      const buf = [];
      i++;
      while (i < lines.length && !/^```\s*$/.test(lines[i])) {
        buf.push(lines[i]);
        i++;
      }
      if (i < lines.length) i++;
      root.append(buildCodeBlock(lang, buf.join("\n")));
      continue;
    }

    // Horizontal rule
    if (/^\s*(?:---+|===+|\*\*\*+)\s*$/.test(line)) {
      root.append(node("hr"));
      i++;
      continue;
    }

    // Heading
    const heading = line.match(/^(#{1,4})\s+(.+)$/);
    if (heading) {
      const h = node("h" + heading[1].length);
      h.append(renderInline(heading[2].trim()));
      root.append(h);
      i++;
      continue;
    }

    // Table
    if (line.includes("|") && i + 1 < lines.length && /^\s*\|?(?:\s*:?-+:?\s*\|)+\s*:?-+:?\s*\|?\s*$/.test(lines[i + 1])) {
      const headers = parseTableCells(line);
      i += 2;
      const tableWrap = node("div", "", "md-table-wrap");
      const table = node("table");
      const thead = node("thead");
      const headRow = node("tr");
      headers.forEach((h) => {
        const th = node("th");
        th.append(renderInline(h));
        headRow.append(th);
      });
      thead.append(headRow);
      table.append(thead);
      const tbody = node("tbody");
      while (i < lines.length && lines[i].includes("|") && lines[i].trim()) {
        const row = node("tr");
        const cells = parseTableCells(lines[i]);
        for (let c = 0; c < headers.length; c++) {
          const td = node("td");
          td.append(renderInline(cells[c] ?? ""));
          row.append(td);
        }
        tbody.append(row);
        i++;
      }
      table.append(tbody);
      tableWrap.append(table);
      root.append(tableWrap);
      continue;
    }

    // Blockquote
    if (/^\s*>\s?/.test(line)) {
      const quoteLines = [];
      while (i < lines.length && /^\s*>\s?/.test(lines[i])) {
        quoteLines.push(lines[i].replace(/^\s*>\s?/, ""));
        i++;
      }
      const bq = node("blockquote");
      bq.append(renderInline(quoteLines.join(" ")));
      root.append(bq);
      continue;
    }

    // Unordered list (with optional task checkboxes)
    if (/^\s*[-*]\s+/.test(line)) {
      const ul = node("ul");
      let hasTask = false;
      while (i < lines.length && /^\s*[-*]\s+/.test(lines[i])) {
        const itemText = lines[i].replace(/^\s*[-*]\s+/, "");
        const li = node("li");
        const taskMatch = itemText.match(/^\[( |x|X)\]\s+(.+)$/);
        if (taskMatch) {
          hasTask = true;
          li.className = "md-task-item";
          const cb = node("input");
          cb.type = "checkbox";
          cb.checked = taskMatch[1].toLowerCase() === "x";
          cb.disabled = true;
          li.append(cb, renderInline(taskMatch[2]));
        } else {
          li.append(renderInline(itemText));
        }
        ul.append(li);
        i++;
      }
      if (hasTask) ul.className = "md-task-list";
      root.append(ul);
      continue;
    }

    // Ordered list
    if (/^\s*\d+\.\s+/.test(line)) {
      const ol = node("ol");
      while (i < lines.length && /^\s*\d+\.\s+/.test(lines[i])) {
        const li = node("li");
        li.append(renderInline(lines[i].replace(/^\s*\d+\.\s+/, "")));
        ol.append(li);
        i++;
      }
      root.append(ol);
      continue;
    }

    // Paragraph (coalesce contiguous plain lines)
    const paraLines = [];
    while (
      i < lines.length &&
      lines[i].trim() &&
      !/^```/.test(lines[i]) &&
      !/^(#{1,4})\s+/.test(lines[i]) &&
      !/^\s*[-*]\s+/.test(lines[i]) &&
      !/^\s*\d+\.\s+/.test(lines[i]) &&
      !/^\s*>\s?/.test(lines[i]) &&
      !/^\s*(?:---+|===+|\*\*\*+)\s*$/.test(lines[i])
    ) {
      paraLines.push(lines[i]);
      i++;
    }
    const p = node("p");
    paraLines.forEach((pLine, idx) => {
      if (idx > 0) p.append(node("br"));
      p.append(renderInline(pLine));
    });
    root.append(p);
  }
  return root;
}

/* Alerts, Dialogs, Locking & API */
function notice(text) {
  const box = el("notice");
  box.replaceChildren();
  if (!text) {
    box.hidden = true;
    return;
  }
  box.append(svgIcon("alert", 17));
  box.append(node("div", text, "inline-alert-body"));
  const dismiss = node("button", "", "icon-button");
  dismiss.type = "button";
  dismiss.setAttribute("aria-label", "Dismiss notice");
  dismiss.append(svgIcon("close", 14));
  dismiss.addEventListener("click", () => notice(""));
  box.append(dismiss);
  box.hidden = false;
}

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
  const response = await fetch(path, body === undefined ? {cache: "no-store", headers: accountHeaders()} : {
    method: "POST",
    headers: {"Content-Type": "application/json", "X-Workspace-Auth": "1", ...accountHeaders()},
    body: JSON.stringify(body),
  });
  const mime = response.headers.get("Content-Type") || "";
  if (!mime.startsWith("application/json")) throw new Error("The workspace returned an unexpected response format.");
  const result = await response.json();
  if (response.status === 401 && accountSession.profile && !["/api/login", "/api/register"].includes(path)) {
    location.reload();
  }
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

/* Composer Auto-Expand & Mode */
function autoResizeComposer() {
  const input = el("goal");
  input.style.height = "auto";
  input.style.height = Math.min(Math.max(input.scrollHeight, 40), 192) + "px";
}

function updateCharHint() {
  const input = el("goal");
  const len = input.value.length;
  const max = input.maxLength || 3000;
  el("char-hint").textContent = len > 0 ? `${len} / ${max}` : "";
}

function mode(value, focus = false) {
  el("compose-mode").value = state.caps.conversation && value === "chat" ? "chat" : "plan";
  const chat = el("compose-mode").value === "chat";
  el("goal").maxLength = chat ? 3000 : 500;
  el("goal").placeholder = chat ? "Message Workspace Agent…" : "Describe the task you want to plan…";
  el("send").setAttribute("aria-label", chat ? "Review message" : "Review plan request");
  el("composer-caption").textContent = chat ? "You review anything shared with the model." : "Actions require your approval.";
  updateCharHint();
  if (focus) el("goal").focus();
}

function suggestion(iconName, tone, title, text, action) {
  const content = button("", action, "suggestion " + tone);
  const glyph = node("span", "", "tile-icon");
  glyph.setAttribute("aria-hidden", "true");
  glyph.append(svgIcon(iconName, 18));
  const copy = node("span");
  copy.append(node("strong", title), node("small", text));
  const arrow = svgIcon("arrow-right", 15, "blueprint-arrow");
  content.append(glyph, copy, arrow);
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
  el("dictation").hidden = !caps.voice?.available;

  const connected = googleAvailable() && caps.google_connected;
  el("apps-dot").classList.toggle("is-connected", Boolean(connected));
  el("sidebar-apps-badge").textContent = connected ? "Connected" : "";
  el("sidebar-apps-badge").classList.toggle("is-connected", Boolean(connected));

  el("welcome-copy").textContent = caps.conversation ?
    "Chat naturally, attach files, or plan tasks across your apps. You approve every step before it runs." :
    "Choose an example or describe a task to review before running.";

  const fill = (text, choice) => {
    el("goal").value = text;
    autoResizeComposer();
    mode(choice, true);
  };

  const grid = el("suggestions");
  if (caps.conversation) {
    grid.classList.remove("three-col");
    const items = [
      suggestion("chat", "tone-chat", "Ask a question", "Get clear explanations, ideas, or help writing.",
        () => fill("Explain how I can turn a set of notes into an action plan.", "chat")),
      suggestion("plan", "tone-plan", "Plan a multi-step task", "See the plan and approve each step before it runs.",
        () => fill("Turn my selected notes into an organized checklist.", "plan")),
      suggestion("file", "tone-files", "Analyze a file", "Upload a document, PDF, spreadsheet, or notes.",
        () => el("file-input").click()),
    ];
    if (has("search-web") || has("extract-website")) {
      items.push(suggestion("globe", "tone-web", "Search or read the web", "Look up public info or summarize a webpage.",
        () => toolMenu()));
    } else if (has("managed-file")) {
      items.push(suggestion("folder", "tone-web", "Organize workspace files", "Browse, read, or tidy files in your folder.",
        () => managedMenu()));
    } else {
      items.push(suggestion("apps", "tone-web", "Connect your apps", "Check Google Drive, Docs, Sheets, Gmail, and Calendar.",
        () => showApps()));
    }
    grid.replaceChildren(...items);
  } else {
    grid.classList.add("three-col");
    grid.replaceChildren(...examples.map(([title, text]) =>
      suggestion("plan", "tone-plan", title, "Preview this workflow.", () => fill(text, "plan"))));
  }
}

function renderHistory() {
  const item = (title, handler, current, badge = null) => {
    const btn = node("button", "", "quiet history-button");
    btn.type = "button";
    btn.title = title;
    btn.addEventListener("click", handler);
    if (current) btn.setAttribute("aria-current", "true");
    btn.append(node("span", title, "history-title"));
    if (badge) {
      const pill = node("span", badge.text, "history-badge" + (badge.done ? " is-done" : ""));
      pill.setAttribute("aria-hidden", "true");
      btn.append(pill);
    }
    return btn;
  };

  const query = state.filter.trim().toLowerCase();
  const matches = (text) => !query || String(text || "").toLowerCase().includes(query);

  const chats = state.history
    .filter((chat) => matches(chat.title || "Conversation"))
    .map((chat) => {
      const row = node("div", "", "conversation-row");
      const more = button("⋯", () => conversationOptions(chat), "quiet conversation-more");
      more.setAttribute("aria-label", "Options for " + chat.title);
      more.setAttribute("aria-haspopup", "dialog");
      row.append(item(chat.title || "Conversation", () => openChat(chat.id), state.active === chat.id), more);
      return row;
    });
  const workflows = state.chats
    .filter((run) => matches(run.objective || "Saved workflow"))
    .map((run) => {
      const badge = typeof run.tasks === "number" && run.tasks > 0 ?
        {text: `${run.verified}/${run.tasks}`, done: run.verified === run.tasks} : null;
      return item(run.objective || "Saved workflow", () => openRun(run.id, true), state.run?.id === run.id, badge);
    });

  el("chat-history").replaceChildren(...(chats.length ? chats : [node("p", query ? "No matching conversations." : "No conversations yet.", "history-empty")]));
  el("workflow-section").hidden = state.chats.length === 0 || (query && workflows.length === 0);
  el("workflow-history").replaceChildren(...(workflows.length ? workflows : [node("p", "No saved workflows yet.", "history-empty")]));
}

function renderChat() {
  const messages = [...state.turns, ...state.extra];
  const isWelcome = !messages.length && !state.run;
  el("welcome").hidden = !isWelcome;
  el("main").classList.toggle("is-welcome", isWelcome);
  const rows = messages.map((item) => {
    const isUser = item.role === "user";
    const row = node("article", "", "message " + (isUser ? "user" : "assistant"));
    if (!isUser) {
      const icon = node("span", "", "message-avatar");
      icon.setAttribute("aria-hidden", "true");
      icon.append(svgIcon("sparkle", 15));
      row.append(icon);
    }
    const content = node("div", "", "message-body-wrap");
    content.append(node("span", isUser ? "You" : "Workspace Agent", "sr-only"));

    const bubble = node("div", "", "bubble");
    if (isUser) {
      bubble.textContent = item.text;
    } else {
      bubble.append(renderMarkdown(item.text));
    }
    content.append(bubble);

    if (!isUser) {
      const footer = node("div", "", "message-footer");
      if (item.kind === "workflow" && item.objective) {
        const wfBtn = button("Review workflow request", () => reviewPlan(item.objective), "secondary compact");
        wfBtn.prepend(svgIcon("plan", 14));
        footer.append(wfBtn);
      }
      const copyBtn = button("", () => copyText(item.text, copyBtn), "quiet compact message-copy");
      copyBtn.append(svgIcon("copy", 13), node("span", "Copy", "copy-label"));
      footer.append(copyBtn);
      content.append(footer);
    }
    row.append(content);
    return row;
  });
  el("messages").replaceChildren(...rows);
  el("export-chat").hidden = messages.length === 0;
  const title = state.history.find((item) => item.id === state.active)?.title;
  el("thread-title").textContent = title || (state.run ? (state.run.goal || "Workflow") : "New conversation");
  renderHistory();
  requestAnimationFrame(updateJumpButton);
}

function newChat() {
  if (state.busy) return;
  state.active = null;
  state.turns = [];
  state.extra = [];
  state.run = null;
  state.expandedSteps.clear();
  state.selected.clear();
  el("goal").value = "";
  autoResizeComposer();
  updateCharHint();
  renderAttachments();
  renderRun();
  renderChat();
  persist();
  notice("");
  toggleSidebar(false);
  mode("chat", true);
}

function rememberConversation(data) {
  const prior = state.history.find((entry) => entry.id === data.id);
  const title = prior?.title || data.messages.find((item) => item.role === "user")?.text.replace(/\s+/g, " ").slice(0, 65) || "Conversation";
  const entry = {id: data.id, title, run: prior?.run || null};
  state.history = [entry, ...state.history.filter((item) => item.id !== data.id)].slice(0, 25);
  state.active = data.id;
  state.turns = data.messages;
  state.extra = [];
  persist();
}

function isRunActive(run) {
  if (!run?.steps?.length) return false;
  return !run.steps.every((step) => step.status === "verified");
}

function openChat(id) {
  return perform("Opening conversation…", async () => {
    const messages = await api("/api/conversation/" + encodeURIComponent(id));
    const runId = state.history.find((entry) => entry.id === id)?.run;
    const saved = validId(runId) ? await api("/api/run/" + runId).catch(() => null) : null;
    state.run = isRunActive(saved) ? saved : null;
    state.expandedSteps.clear();
    rememberConversation(messages);
    renderRun();
    renderChat();
    mode("chat");
    toggleSidebar(false);
  });
}

async function loadHistory() {
  if (isDynamic()) state.chats = (await api("/api/runs")).runs;
  renderHistory();
}

function openRun(id, separate = false) {
  return perform("Opening saved workflow…", async () => {
    if (separate) { state.active = null; state.turns = []; state.extra = []; }
    state.expandedSteps.clear();
    await handleRun(await api("/api/run/" + encodeURIComponent(id)), false);
    toggleSidebar(false);
  });
}

function reviewPlan(goal, fromComposer = false) {
  if (!goal || goal.length > 500) return notice("Enter a task objective of up to 500 characters.");
  const send = async () => {
    const saved = await api("/api/preview", {goal, ...(isDynamic() ? {files: Array.from(state.selected), id: state.active} : {})});
    if (saved.reply) {
      state.run = null;
      rememberConversation(saved);
      el("goal").value = "";
      autoResizeComposer();
      updateCharHint();
      renderRun();
      renderChat();
      mode("chat");
      return;
    }
    if (fromComposer) {
      state.extra.push({role: "user", text: goal});
      el("goal").value = "";
      autoResizeComposer();
      updateCharHint();
    }
    state.expandedSteps.clear();
    await handleRun(saved);
  };
  const description = state.caps.planning === "configured-model" ?
    "The configured model receives this objective and selected source names. It can make one correction request for an invalid plan. Sharing file contents requires separate approval." :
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
    if (state.run && !isRunActive(state.run)) {
      state.run = null;
      renderRun();
    }
    rememberConversation(next);
    el("goal").value = "";
    autoResizeComposer();
    updateCharHint();
    renderChat();
  });
}

/* Approvals & Permissions */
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

function actionCard(title, facts, meta = {}) {
  const card = node("article", "", "action" + (meta.risk ? " " + meta.risk : ""));
  const header = node("div", "", "action-header");
  if (meta.icon) {
    const icon = node("span", "", "step-app-icon");
    icon.append(svgIcon(meta.icon, 16));
    header.append(icon);
  }
  header.append(node("h3", title));
  if (meta.consequence) header.append(node("span", meta.consequence, "consequence-badge"));
  card.append(header, describe(facts));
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
      const isSend = tool === "send-gmail-draft";
      actions.push(actionCard(operations[tool] || "Change Google Workspace", facts, {
        icon: appIconName(tool),
        consequence: isSend ? "External email" : "Google Workspace",
        risk: isSend ? "risk-high" : "",
      }));
    }
    for (const decision of Object.values(operator)) {
      required.add("operator");
      const hasSubmission = Boolean(decision.input?.request);
      if (hasSubmission) required.add("submission");
      const card = actionCard(operations[decision.tool] || "Use a tool", operatorFacts(decision), {
        icon: appIconName(decision.tool),
        consequence: hasSubmission ? "External submission" :
          decision.tool === "search-web" ? "Leaves this device" : "Tool action",
        risk: hasSubmission ? "risk-high" : "",
      });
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
        maximum_requests: disclosure.max_attempts,
      }, {icon: "sparkle", consequence: "Leaves this device", risk: "risk-disclosure"}));
    }
    for (const write of run.writes || []) {
      if (write.google_action || hasOperatorTool(run, write) || disclosures.some((item) => item.task === write.task)) continue;
      actions.push(actionCard(write.title || "Create a local file", {file: write.path?.split("/").pop(),
        ...(write.draft ? {generated_content: write.draft} : {})}, {
        icon: appIconName(write.tool),
        consequence: "Local workspace",
      }));
    }
  } else if (!run.approved || run.planner === "horizon-catalog") {
    for (const [target, values] of Object.entries(run.proposed || {})) {
      const app = target.split(":")[0];
      const {source_outputs: sourceOutputs, ...payload} = values;
      actions.push(actionCard(operations[app] || "Run approved workflow action",
        {...(run.mode === "google" ? {destination: target} : {}), ...payload,
          ...(sourceOutputs ? {earlier_outputs: sourceOutputs.split(", ").map((item) => operations[item.split(":")[0]] || "Earlier verified task")} : {})},
        {icon: appIconName(app), consequence: run.mode === "google" ? "Google Workspace" : "Workflow action"}));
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
  const scope = actions.length && run.unsupported?.length ? node("p", "This approval covers only the actions below. Still unresolved: " +
    run.unsupported.join(" · "), "inline-alert-body") : null;
  el("approval-actions").replaceChildren(...(scope ? [scope] : []), ...actions);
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

/* Artifacts */
function verifiedLink(run, artifact) {
  if (!validId(run.id) || typeof artifact.task !== "string" || !/^[a-z][a-z0-9-]{0,31}$/.test(artifact.task)) return null;
  const expected = "/api/artifact/" + run.id + "/" + artifact.task;
  return artifact.download === expected ? expected : null;
}

function isTextPreviewable(filename, app) {
  if (app === "managed-file") return false;
  const ext = (filename || "").split(".").pop()?.toLowerCase();
  return ["txt", "md", "csv", "json"].includes(ext);
}

function parseCsv(text) {
  const rows = [];
  let row = [];
  let cell = "";
  let inQuotes = false;
  const src = String(text || "").replace(/\r\n?/g, "\n");
  for (let i = 0; i < src.length; i++) {
    const ch = src[i];
    if (inQuotes) {
      if (ch === '"' && src[i + 1] === '"') { cell += '"'; i++; }
      else if (ch === '"') inQuotes = false;
      else cell += ch;
    } else if (ch === '"') {
      inQuotes = true;
    } else if (ch === ",") {
      row.push(cell); cell = "";
    } else if (ch === "\n") {
      row.push(cell); rows.push(row); row = []; cell = "";
    } else {
      cell += ch;
    }
  }
  if (cell.length || row.length) { row.push(cell); rows.push(row); }
  return rows.filter((r) => r.some((v) => v !== ""));
}

function renderCsvPreview(text) {
  const rows = parseCsv(text);
  if (!rows.length) return node("pre", text, "preserve");
  const headers = rows[0];
  let bodyRows = rows.slice(1);
  let sortCol = -1;
  let sortAsc = true;
  let filterText = "";

  const wrap = node("div", "", "dialog-body");
  wrap.className = "";
  const controls = node("div", "", "csv-preview-controls");
  const filter = node("input", "", "csv-filter");
  filter.type = "search";
  filter.placeholder = "Filter rows…";
  filter.setAttribute("aria-label", "Filter CSV rows");
  const meta = node("span", `${bodyRows.length} rows × ${headers.length} cols`, "csv-meta");
  controls.append(filter, meta);

  const tableWrap = node("div", "", "csv-table-wrap");
  const table = node("table", "", "csv-table");
  const thead = node("thead");
  const tbody = node("tbody");
  table.append(thead, tbody);
  tableWrap.append(table);

  const draw = () => {
    const q = filterText.trim().toLowerCase();
    let visible = q ? bodyRows.filter((r) => r.some((v) => String(v || "").toLowerCase().includes(q))) : [...bodyRows];
    if (sortCol >= 0) {
      visible.sort((a, b) => {
        const av = String(a[sortCol] ?? "");
        const bv = String(b[sortCol] ?? "");
        const an = Number(av), bn = Number(bv);
        const cmp = av !== "" && bv !== "" && !Number.isNaN(an) && !Number.isNaN(bn)
          ? an - bn : av.localeCompare(bv, undefined, {numeric: true, sensitivity: "base"});
        return sortAsc ? cmp : -cmp;
      });
    }
    meta.textContent = `${visible.length} of ${bodyRows.length} rows`;

    const hr = node("tr");
    headers.forEach((h, idx) => {
      const th = node("th");
      const indicator = sortCol === idx ? (sortAsc ? " ↑" : " ↓") : "";
      const btn = button((h || `Column ${idx + 1}`) + indicator, () => {
        if (sortCol === idx) sortAsc = !sortAsc;
        else { sortCol = idx; sortAsc = true; }
        draw();
      }, "sort-btn");
      th.append(btn);
      hr.append(th);
    });
    thead.replaceChildren(hr);

    tbody.replaceChildren(...visible.map((r) => {
      const tr = node("tr");
      for (let c = 0; c < headers.length; c++) tr.append(node("td", r[c] ?? ""));
      return tr;
    }));
  };

  filter.addEventListener("input", () => { filterText = filter.value; draw(); });
  draw();
  const container = node("div", "", "csv-container");
  container.append(controls, tableWrap);
  return container;
}

function previewTextArtifact(link, filename) {
  return perform("Loading verified preview…", async () => {
    const response = await fetch(link, {cache: "no-store"});
    if (!response.ok) throw new Error("Verified deliverable unavailable.");
    const text = await response.text();
    const lower = filename.toLowerCase();
    const body = node("div");
    if (lower.endsWith(".md")) {
      body.append(renderMarkdown(text));
    } else if (lower.endsWith(".csv")) {
      body.append(renderCsvPreview(text));
    } else if (lower.endsWith(".json")) {
      try {
        body.append(buildCodeBlock("json", JSON.stringify(JSON.parse(text), null, 2)));
      } catch {
        body.append(node("pre", text, "preserve"));
      }
    } else {
      body.append(buildCodeBlock("text", text));
    }
    const download = node("a", "Download file", "artifact-download");
    download.href = link;
    download.download = filename;
    dialog(filename, body, download);
  });
}

function fileStyleMeta(filename) {
  const ext = (filename || "").split(".").pop()?.toLowerCase() || "";
  if (ext === "docx") return {cls: "ext-docx", badge: "WORD"};
  if (ext === "xlsx" || ext === "csv") return {cls: "ext-xlsx", badge: ext.toUpperCase()};
  if (ext === "pptx") return {cls: "ext-pptx", badge: "PPT"};
  if (ext === "pdf") return {cls: "ext-pdf", badge: "PDF"};
  if (["png", "jpg", "jpeg", "webp"].includes(ext)) return {cls: "ext-img", badge: ext.toUpperCase()};
  if (["md", "txt", "json"].includes(ext)) return {cls: "ext-md", badge: ext.toUpperCase()};
  return {cls: "", badge: ext ? ext.toUpperCase() : "FILE"};
}

function artifactRow(run, artifact) {
  const link = verifiedLink(run, artifact);
  if (!link) return null;
  const task = findTask(artifact.task, run);
  const filename = artifact.path?.split("/").pop() || "Verified file";
  const styleMeta = fileStyleMeta(filename);
  const row = node("div", "", "artifact");
  const icon = node("span", "", "tile-icon" + (styleMeta.cls ? " " + styleMeta.cls : ""));
  icon.setAttribute("aria-hidden", "true");
  icon.append(svgIcon(artifact.kind === "folder" ? "folder" : fileIconName(filename), 17));
  row.append(icon);

  const info = node("div", "", "artifact-info");
  info.append(node("strong", filename, "artifact-name"));
  const meta = node("div", "", "artifact-meta");
  meta.append(
    node("span", artifact.kind === "folder" ? "FOLDER" : artifact.kind === "receipt" ? "RECEIPT" : styleMeta.badge,
      "artifact-badge" + (styleMeta.cls ? " " + styleMeta.cls : "")),
    node("span", artifact.kind === "folder" ? artifact.path : artifact.kind === "receipt" ? "Execution receipt" : fileTypeLabel(filename, task?.app)),
    node("span", "·"),
    node("span", "Verified")
  );
  info.append(meta);
  row.append(info);

  const actions = node("div", "", "artifact-actions");
  if (artifact.kind === "folder" || artifact.kind === "receipt") {
    const viewBtn = button("View receipt", () => showManaged(link));
    viewBtn.prepend(svgIcon("eye", 14));
    actions.append(viewBtn);
  } else if (/\.(docx|xlsx|pptx|pdf)$/i.test(filename)) {
    const viewBtn = button("Preview text", () => perform("Opening verified document…", async () => {
      const {text} = await api(link + "/text");
      const download = node("a", "Download file", "artifact-download");
      download.href = link;
      download.download = filename;
      dialog(filename, node("pre", text, "preserve"), download);
    }));
    actions.append(viewBtn);
  } else if (isTextPreviewable(filename, task?.app)) {
    const prevBtn = button("Preview", () => previewTextArtifact(link, filename));
    prevBtn.prepend(svgIcon("eye", 14));
    actions.append(prevBtn);
  }
  if (state.caps.adaptive_planning && ["browser-workflow", "windows-application"].includes(task?.app)) {
    const nextBtn = button("Plan next step", () => askOperatorContext(run, task));
    nextBtn.prepend(svgIcon("replan", 14));
    actions.append(nextBtn);
  }
  if (artifact.kind !== "folder" && artifact.kind !== "receipt") {
    const anchor = node("a", "Download", "artifact-download");
    anchor.href = link;
    anchor.download = "";
    anchor.prepend(svgIcon("download", 14));
    actions.append(anchor);
  }
  row.append(actions);
  return row;
}

/* Execution Run View */
function stepExplanation(step) {
  if (step.local_precommit_failure) return "Stopped before a local file was committed. Failed check: " + step.local_precommit_failure.replaceAll("-", " ") + ".";
  if (step.status === "verified") return "Result independently verified against workspace receipts.";
  if (step.status === "needs-approval") return "Staged and waiting for your explicit review and approval.";
  if (step.status === "uncertain") return "Outcome could not be confirmed after dispatch; recheck state instead of blindly repeating.";
  if (step.status === "blocked") return "Waiting for required upstream tasks to be verified first.";
  if (step.status === "approval-stale") return "Input or source changed since approval; requires fresh review.";
  if (step.status === "source-unverified") return "Required source could not be verified before execution.";
  if (step.status === "retrieval-failed") return "The read-only source request failed. Dependent work is waiting for a verified source.";
  if (step.status === "budget-blocked") return "Stopped because the workflow call limit was reached.";
  return "Ready in queue.";
}

function getStageInfo(run, pending, allDone, uncertain) {
  if (!run.steps?.length) return {status: "No actions available", pillClass: "is-warning", icon: "alert", stage: "Nothing was run"};
  if (run.paused) return {status: "Paused", pillClass: "is-paused", icon: "pause", stage: "Paused — ready to resume"};
  if (run.goal_checks?.length) return {status: "Goal check failed", pillClass: "is-warning", icon: "alert", stage: run.goal_checks.join(" ")};
  if (allDone && run.semantic_review_required) return {status: "Content review needed", pillClass: "is-warning", icon: "alert", stage: "Review factual accuracy and coverage against the approved sources."};
  if (allDone && run.unsupported?.length) return {status: "Partially complete", pillClass: "is-warning", icon: "alert", stage: "Planned actions verified; other work remains unresolved"};
  if (allDone && run.planner === "dynamic-local") return {status: "Plan verified", pillClass: "is-complete", icon: "check", stage: "Review the deliverables against your objective."};
  if (allDone) return {status: "Complete", pillClass: "is-complete", icon: "check", stage: "Task completed"};
  if (uncertain) return {status: "Needs attention", pillClass: "is-warning", icon: "alert", stage: "Action requires attention"};
  if (pending) return {status: "Needs approval", pillClass: "is-warning", icon: "shield", stage: "Waiting for your approval"};
  if (run.approved) return {status: "In progress", pillClass: "", icon: "play", stage: "Working with approved steps"};
  return {status: "In progress", pillClass: "", icon: "plan", stage: "Preparing a plan"};
}

function setStepView(view) {
  state.stepView = view === "dag" ? "dag" : "list";
  const isDag = state.stepView === "dag";
  el("view-steps-list").setAttribute("aria-pressed", String(!isDag));
  el("view-steps-dag").setAttribute("aria-pressed", String(isDag));
  el("steps").hidden = isDag;
  el("dag-view").hidden = !isDag;
  if (isDag && state.run) renderDag(state.run);
}

function renderDag(run) {
  const host = el("dag-view");
  const steps = run.steps || [];
  if (!steps.length) { host.replaceChildren(); return; }

  const depthOf = new Map();
  const byId = new Map(steps.map((s) => [s.id || s.app, s]));
  const getDepth = (id, seen = new Set()) => {
    if (depthOf.has(id)) return depthOf.get(id);
    if (seen.has(id)) return 0;
    seen.add(id);
    const step = byId.get(id);
    const d = step?.needs?.length ? 1 + Math.max(...step.needs.map((n) => getDepth(n, seen))) : 0;
    depthOf.set(id, d);
    return d;
  };
  steps.forEach((s) => getDepth(s.id || s.app));

  const layers = new Map();
  for (const s of steps) {
    const d = depthOf.get(s.id || s.app) || 0;
    if (!layers.has(d)) layers.set(d, []);
    layers.get(d).push(s);
  }

  const canvas = node("div", "", "dag-canvas");
  const svg = document.createElementNS(SVG_NS, "svg");
  svg.setAttribute("class", "dag-svg");
  svg.setAttribute("aria-hidden", "true");
  canvas.append(svg);

  const nodeEls = new Map();
  for (const [, colSteps] of [...layers.entries()].sort((a, b) => a[0] - b[0])) {
    const col = node("div", "", "dag-col");
    for (const step of colSteps) {
      const id = step.id || step.app;
      const isVerified = step.status === "verified";
      const isAttention = ["uncertain", "approval-stale", "source-unverified", "budget-blocked"].includes(step.status);
      const card = node("button", "", "dag-node" + (isVerified ? " is-verified" : isAttention ? " is-attention" : ""));
      card.type = "button";
      const top = node("div", "", "dag-node-top");
      top.append(svgIcon(appIconName(step.app), 13), node("span", statuses[step.status] || "Waiting"));
      card.append(top, node("span", step.label || operations[step.app] || id, "dag-node-title"));
      card.addEventListener("click", () => {
        state.expandedSteps.add(id);
        setStepView("list");
        renderRun();
      });
      col.append(card);
      nodeEls.set(id, card);
    }
    canvas.append(col);
  }
  host.replaceChildren(canvas);

  requestAnimationFrame(() => {
    const canvasRect = canvas.getBoundingClientRect();
    if (!canvasRect.width) return;
    svg.setAttribute("viewBox", `0 0 ${canvasRect.width} ${canvasRect.height}`);
    svg.replaceChildren();
    for (const step of steps) {
      const targetEl = nodeEls.get(step.id || step.app);
      if (!targetEl || !step.needs?.length) continue;
      const tr = targetEl.getBoundingClientRect();
      const x2 = tr.left - canvasRect.left;
      const y2 = tr.top - canvasRect.top + tr.height / 2;
      for (const dep of step.needs) {
        const srcEl = nodeEls.get(dep);
        if (!srcEl) continue;
        const sr = srcEl.getBoundingClientRect();
        const x1 = sr.right - canvasRect.left;
        const y1 = sr.top - canvasRect.top + sr.height / 2;
        const cx = (x1 + x2) / 2;
        const path = document.createElementNS(SVG_NS, "path");
        path.setAttribute("d", `M ${x1} ${y1} C ${cx} ${y1}, ${cx} ${y2}, ${x2} ${y2}`);
        path.setAttribute("class", "dag-edge" + (byId.get(dep)?.status === "verified" ? " is-verified" : ""));
        svg.append(path);
      }
    }
  });
}

const EVENT_TEXT = {
  "plan-preview": "Prepared initial plan",
  "write-preview": "Staged actions for review",
  "model-plan-validated": "Validated workflow steps",
  "revalidation-started": "Rechecked current progress and inputs",
  "hosted-content-consent": "Recorded source sharing approval",
  "operator-action-consent": "Recorded tool action approval",
  "exact-simulated-write-grant": "Recorded exact approval",
  "exact-google-write-grant": "Recorded Google Workspace approval",
  "provider-acknowledgment": "Received provider confirmation",
  verified: "Verified output independently",
  "advance-finished": "Finished execution pass",
  "workflow-paused": "Paused workflow",
  "workflow-resumed": "Resumed workflow",
  "workflow-replanned": "Revised remaining steps",
  "needs-intervention": "Flagged action for review",
  "provider-outcome-unknown": "Provider response uncertain; preserved state",
  "stage-approval-invalidated": "Cleared stale approval after input change",
  "connected-dependency-repaired": "Linked verified output to dependent step",
};

function renderActivityLog(run) {
  const details = el("activity-details");
  const list = el("activity-log");
  const events = (run.events || []).filter((e) => e.event !== "charged");
  details.hidden = !events.length;
  if (!events.length) { list.replaceChildren(); return; }
  list.replaceChildren(...events.slice(-20).reverse().map((event) => {
    const li = node("li", "", "activity-entry");
    const dot = node("span", "", "activity-dot");
    dot.setAttribute("aria-hidden", "true");
    const label = EVENT_TEXT[event.event] || event.event.replaceAll("-", " ");
    const target = event.task ? ` · ${taskLabel(event.task, run)}` : "";
    const reason = event.reason ? ` (${event.reason})` : "";
    li.append(dot, node("span", label + target + reason));
    return li;
  }));
}

function renderRun() {
  const run = state.run;
  el("main").classList.toggle("has-run", Boolean(run));
  el("main").classList.toggle("is-welcome", !run && !(state.turns.length + state.extra.length));
  el("execution-pane").hidden = !run;
  el("run").hidden = !run;
  const pending = renderApproval(run);
  if (!run) return;

  const steps = run.steps || [];
  const finished = steps.filter((step) => step.status === "verified").length;
  const allDone = Boolean(steps.length && finished === steps.length);
  const uncertain = steps.some((step) => ["uncertain", "approval-stale", "source-unverified", "retrieval-failed", "budget-blocked"].includes(step.status));
  const simulated = (run.mode === "simulated" && !isDynamic()) || state.caps.mock_demo;
  const info = getStageInfo(run, pending, allDone, uncertain);

  el("studio-objective").textContent = run.goal || (simulated ? "Offline demonstration" : "Active workflow");
  el("run-icon").replaceChildren(svgIcon(info.icon, 18));
  el("stage-label").textContent = info.stage;
  el("run-status").textContent = info.status;
  el("run-status").className = "status-pill" + (info.pillClass ? " " + info.pillClass : "");

  el("summary").textContent = (steps.length ? `${finished} of ${steps.length} tasks verified` :
    "No supported tasks in this plan") + (simulated ? " · Offline demonstration" : "");
  el("progress").setAttribute("aria-valuemax", String(Math.max(steps.length, 1)));
  el("progress").setAttribute("aria-valuenow", String(finished));
  el("progress-fill").style.width = (steps.length ? 100 * finished / steps.length : 0) + "%";

  const breakdown = el("run-breakdown");
  const pendingApprovalCount = steps.filter((s) => s.status === "needs-approval").length;
  const attentionCount = steps.filter((s) => ["uncertain", "approval-stale", "source-unverified", "budget-blocked"].includes(s.status)).length;
  const queuedCount = steps.filter((s) => !["verified", "needs-approval", "uncertain", "approval-stale", "source-unverified", "budget-blocked"].includes(s.status)).length;
  const pills = [];
  if (finished > 0) pills.push(node("span", `${finished} verified`, "breakdown-pill is-verified"));
  if (pendingApprovalCount > 0) pills.push(node("span", `${pendingApprovalCount} awaiting approval`, "breakdown-pill is-pending"));
  if (attentionCount > 0) pills.push(node("span", `${attentionCount} needs attention`, "breakdown-pill is-attention"));
  if (queuedCount > 0) pills.push(node("span", `${queuedCount} queued`, "breakdown-pill is-blocked"));
  breakdown.hidden = pills.length === 0;
  breakdown.replaceChildren(...pills);

  el("view-switch-row").hidden = steps.length === 0;

  el("steps").replaceChildren(...steps.map((step) => {
    const taskId = step.id || step.app;
    const isVerified = step.status === "verified";
    const isAttention = ["uncertain", "approval-stale", "source-unverified", "budget-blocked"].includes(step.status);
    const li = node("li", "", "step-item" + (isVerified ? " is-verified" : isAttention ? " is-attention" : ""));

    const trigger = node("button", "", "step-trigger");
    trigger.type = "button";
    const isOpen = state.expandedSteps.has(taskId);
    trigger.setAttribute("aria-expanded", String(isOpen));

    const mark = node("span", isVerified ? "✓" : isAttention ? "!" : "○", "step-mark");
    mark.setAttribute("aria-hidden", "true");
    const appGlyph = node("span", "", "step-app-icon");
    appGlyph.append(svgIcon(appIconName(step.app), 15));

    const main = node("span", "", "step-main");
    main.append(node("span", step.label || operations[step.app] || "Workflow task", "step-title"));
    if (step.app) {
      const appTag = node("span", operations[step.app] || step.app, "step-app-tag");
      appTag.setAttribute("aria-hidden", "true");
      main.append(appTag);
    }
    if (step.preserved) main.append(node("span", "Preserved", "step-badge"));
    if (step.recovered) main.append(node("span", "Recovered", "step-badge"));

    const statusText = node("span", statuses[step.status] || "Waiting", "step-status-text");
    const chevron = svgIcon("chevron", 15, "step-chevron");
    trigger.append(mark, appGlyph, main, statusText, chevron);

    const drawer = node("div", "", "step-drawer" + (isOpen ? " is-open" : ""));
    const drawerInner = node("div", "", "step-drawer-inner");
    const drawerContent = node("div", "", "step-drawer-content");
    drawerContent.append(node("p", "Tool: " + (operations[step.app] || step.app)));
    drawerContent.append(node("p", stepExplanation(step)));
    if (step.needs?.length) {
      drawerContent.append(node("p", "Depends on: " + step.needs.map((dep) => taskLabel(dep, run)).join(", ")));
    }
    const taskEvents = (run.events || []).filter((e) => e.task === taskId);
    if (taskEvents.length) {
      drawerContent.append(node("p", "Activity: " + taskEvents.map((e) => e.event.replaceAll("-", " ")).join(" → ")));
    }
    drawerInner.append(drawerContent);
    drawer.append(drawerInner);

    trigger.addEventListener("click", () => {
      const next = !state.expandedSteps.has(taskId);
      if (next) state.expandedSteps.add(taskId);
      else state.expandedSteps.delete(taskId);
      trigger.setAttribute("aria-expanded", String(next));
      drawer.classList.toggle("is-open", next);
    });

    li.append(trigger, drawer);
    return li;
  }));

  el("intervention").hidden = !uncertain;
  el("intervention").replaceChildren();
  if (uncertain) {
    el("intervention").append(svgIcon("alert", 17),
      node("div", "Some actions need attention. Rechecking saved progress won’t repeat an action with an uncertain outcome.", "inline-alert-body"));
  }

  el("unsupported").hidden = !run.unsupported?.length;
  el("unsupported").replaceChildren();
  if (run.unsupported?.length) {
    el("unsupported").append(svgIcon("alert", 16),
      node("div", "This part isn’t supported: " + (run.unsupported || []).join(" · "), "inline-alert-body"));
    if (!steps.length && !state.caps.google_connected && googleAvailable()) {
      el("unsupported").append(button("Review connected apps", () => showApps(), "secondary compact"));
    }
  }

  el("artifacts").replaceChildren(...(run.artifacts || []).map((artifact) => artifactRow(run, artifact)).filter(Boolean));

  const controls = [];
  const refreshBtn = button("Refresh progress", () => openRun(run.id));
  refreshBtn.prepend(svgIcon("refresh", 14));
  controls.push(refreshBtn);

  if (run.paused) {
    const resBtn = button("Resume workflow", () => setPause(run.id, false), "primary compact");
    resBtn.prepend(svgIcon("play", 14));
    controls.push(resBtn);
  }
  if (!run.paused && !allDone && run.approved && steps.length) {
    const contBtn = button("Continue approved work", () => advance(run.id), "primary compact");
    contBtn.prepend(svgIcon("play", 14));
    controls.push(contBtn);
    if (isDynamic()) {
      const pauseBtn = button("Pause workflow", () => setPause(run.id, true));
      pauseBtn.prepend(svgIcon("pause", 14));
      controls.push(pauseBtn);
    }
  }
  if (state.caps.adaptive_planning && !allDone && steps.length && !steps.some((step) => step.dispatched && step.status !== "verified")) {
    const revBtn = button("Revise remaining work", () => askReplan(run));
    revBtn.prepend(svgIcon("replan", 14));
    controls.push(revBtn);
  }
  el("run-actions").replaceChildren(...controls);

  const metrics = node("p", "Remaining calls: " + run.remaining + " · Workflow ID: " + run.id +
    (run.graph ? ` · Graph depth: ${run.graph.depth}` : ""), "adv-metrics");
  const charges = (run.events || []).filter((event) => event.event === "charged");
  metrics.append(document.createTextNode(` · Verification reads: ${charges.filter((event) => event.role === "verification").length}` +
    ` · Dispatches: ${charges.filter((event) => event.role === "mutation").length} · Preserved tasks: ${steps.filter((step) => step.preserved).length}`));
  const list = node("ul", "", "adv-list");
  for (const step of steps) {
    if (step.needs?.length) list.append(node("li", (step.label || step.app) + " follows " + step.needs.map((task) => taskLabel(task, run)).join(", ")));
  }
  const recent = node("ul", "", "adv-list");
  for (const event of (run.events || []).slice(-25)) {
    recent.append(node("li", [event.event.replaceAll("-", " "), event.task, event.reason].filter(Boolean).join(" · ")));
  }
  el("advanced-body").replaceChildren(metrics, ...(list.childElementCount ? [list] : []), ...(recent.childElementCount ? [recent] : []));
  renderActivityLog(run);
  setStepView(state.stepView);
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
    toast(paused ? "Workflow paused" : "Workflow resumed", paused ? "pause" : "play");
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

/* Forms & Operator Flows */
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
  const addTool = (icon, label, fn) => {
    const b = button(label, fn);
    b.prepend(svgIcon(icon, 16));
    list.append(b);
  };
  if (has("managed-file")) addTool("folder", "Manage workspace files", managedMenu);
  if (has("browser-workflow")) addTool("browser", "Inspect a page in Edge", () =>
    simpleForm("Inspect a web page", "Use a public HTTPS site enabled for this workspace.", [["url", "Website URL", {type: "url", max: 2048}]],
      "Review browser action", ({url}) => previewOperator("browser-workflow", {
        steps: [{action: "navigate", url}, {action: "inspect"}],
      }, "Inspect a web page")));
  if (has("search-web")) addTool("search", "Search the web", () =>
    simpleForm("Search the web", "The approved query is shared with the configured search provider.", [["query", "Search terms", {max: 200}]],
      "Review query", ({query}) => previewOperator("search-web", query, "Search the public web")));
  if (has("extract-website")) addTool("globe", "Read website text", () =>
    simpleForm("Read website text", "Retrieve text from one public HTTPS page.", [["url", "Website URL", {type: "url", max: 2048}]],
      "Review website action", ({url}) => previewOperator("extract-website", url, "Read a public website")));
  if (has("windows-application") && state.caps.desktop_applications?.length) addTool("windows", "Use a Windows app", () =>
    simpleForm("Use a Windows app", "Select a configured application. Inspect its verified result to plan a follow-up.",
      [["app", "Application", {choices: state.caps.desktop_applications.map((app) => [app, app.replaceAll("-", " ")])}],
        ["action", "Action", {choices: [["launch", "Open app"], ["inspect", "Inspect workspace window"], ["close", "Close unedited window"]]}]],
      "Review Windows action", (values) => previewOperator("windows-application", values, "Use a Windows app")));
  if (has("windows-notepad")) addTool("notepad", "Use Notepad", () => {
    const form = simpleForm("Use Notepad", "Actions are limited to a workspace Notepad window.",
      [["action", "Action", {choices: [["launch", "Open a blank window"], ["inspect", "Inspect text"], ["set-text", "Enter text"],
        ["clear-editor", "Clear text"], ["close-empty", "Close empty window"], ...(has("windows-screenshot") ? [["screenshot", "Capture window"]] : [])]}]],
      "Review Notepad action", ({action, text}) => previewOperator(action === "screenshot" ? "windows-screenshot" : "windows-notepad",
        {action, ...(action === "set-text" ? {text} : {})}, "Use Notepad"));
    const text = formField(form, "text", "Text to enter", {max: 4000, multiline: true, required: false});
    const update = () => { text.parentElement.hidden = form.elements.action.value !== "set-text"; };
    form.elements.action.addEventListener("change", update);
    update();
  });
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
    const result = await api(link + "/receipt");
    const content = node("div");
    if (Array.isArray(result.entries)) {
      const list = node("nav");
      for (const entry of result.entries) {
        const path = result.path === "." ? entry.name : result.path + "/" + entry.name;
        const btn = button((entry.directory ? "Folder · " : "File · ") + entry.name, () => {
          if (entry.directory) previewOperator("managed-file", {action: "list", path}, "List a managed folder");
          else managedRead(path);
        });
        btn.prepend(svgIcon(entry.directory ? "folder" : "file", 15));
        list.append(btn);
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

/* File Attachments & Uploads */
function renderAttachments() {
  el("attachments").hidden = !state.selected.size;
  el("attachments").replaceChildren(...Array.from(state.selected, (name) => {
    const chip = node("span", "", "chip");
    chip.append(svgIcon(fileIconName(name), 13), node("span", name));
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
      toast("Attached " + result.name, "file");
    }
    if (files.length) mode("plan");
  });
}

/* Connected Applications */
function googleAvailable() {
  return !state.caps.mock_demo && (state.caps.execution === "google" || state.caps.connected_sources);
}

function changeConnection(connected) {
  closeDialog();
  return perform(connected ? "Waiting for Google authorization…" : "Disconnecting Google…", async () => {
    state.caps = await api("/api/google/" + (connected ? "connect" : "disconnect"), {});
    if (isDynamic()) state.tools = (await api("/api/tools")).tools;
    renderCapabilities();
    await showApps(true);
  });
}

function appRow(icon, name, detail, statusText, statusClass = "") {
  const row = node("div", "", "app-row");
  const glyph = node("span", "", "app-row-icon");
  glyph.append(svgIcon(icon, 17));
  const info = node("div", "", "app-row-info");
  info.append(node("strong", name), node("small", detail));
  const tag = node("span", statusText, "app-status-tag" + (statusClass ? " " + statusClass : ""));
  row.append(glyph, info, tag);
  return row;
}

async function showApps(inProgress = false) {
  const draw = async () => {
    const content = node("div");
    const grid = node("div", "", "apps-grid");
    const avail = googleAvailable();
    const connected = Boolean(state.caps.google_connected);
    const gState = !avail ? (state.caps.mock_demo ? "Unavailable" : "Configuration required") :
      connected ? "Connected" : "Disconnected";
    const gClass = connected ? "is-connected" : avail ? "is-disconnected" : "";

    if (isDynamic()) {
      const local = (icon, name, detail, enabled) =>
        appRow(icon, name, detail, enabled ? "Enabled" : "Not enabled", enabled ? "is-connected" : "");
      grid.append(
        local("folder", "Managed Workspace Files", "Local files and Word documents", has("managed-file")),
        local("browser", "Microsoft Edge Browser", "Origin-restricted browser automation", has("browser-workflow")),
        local("desktop", "Windows Desktop", "Approved Notepad and allowlisted application actions", has("windows-notepad") || has("windows-application")),
        local("search", "Brave Search", "Public web search with source links", has("search-web")),
        local("browser", "Website Extraction", "Read public HTTPS pages", has("extract-website")),
        local("chat", "Voice Dictation", "Record locally and review before sharing audio", state.caps.voice?.available)
      );
    }

    if (!avail) {
      content.append(node("p", state.caps.mock_demo ? "This workspace is using an offline demonstration." :
        "Google Workspace isn’t configured for this workspace."));
      grid.append(
        appRow("drive", "Google Drive", "Per-file granted sources and binary uploads", gState),
        appRow("docs", "Google Docs", "Native document reading and PDF/Word import", gState),
        appRow("sheets", "Google Sheets", "Bounded range reads and exclusive row writes", gState),
        appRow("gmail", "Gmail", "Message search, drafts, and approved sending", gState),
        appRow("calendar", "Google Calendar", "Owned calendar availability and events", gState)
      );
      content.append(grid);
      dialog("Connected apps", content);
      return;
    }

    content.append(node("p", connected ? "Google Workspace is connected. You choose which sources and actions to use." :
      "Google Workspace is available. Connecting opens Google authorization for the configured test account."));

    grid.append(
      appRow("drive", "Google Drive", state.caps.google_writes_enabled ? "Per-file reads and approved uploads" : "Per-file reads", gState, gClass),
      appRow("docs", "Google Docs", "Native document reading and export", gState, gClass),
      appRow("sheets", "Google Sheets", state.caps.google_writes_enabled ? "Bounded reads and approved reserved row writes" : "Bounded range reads", gState, gClass),
      appRow("gmail", "Gmail", state.caps.gmail_send_enabled ? "Read, draft, and separately approved send" :
        state.caps.google_writes_enabled ? "Read and approved unsent drafts" : "Read and import selected attachments",
        state.caps.gmail_enabled ? gState : "Not enabled", state.caps.gmail_enabled ? gClass : ""),
      appRow("calendar", "Google Calendar", state.caps.google_writes_enabled ? "Availability and approved event creation" : "Availability and event reads", gState, gClass)
    );
    content.append(grid);

    const control = button(connected ? "Disconnect Google" : "Connect Google", () => changeConnection(!connected),
      connected ? "secondary" : "primary");
    if (!connected || !isDynamic()) {
      dialog("Connected apps", content, control);
      return;
    }
    const {sources} = await api("/api/google/sources");
    const list = node("nav");
    const addAction = (icon, label, fn) => {
      const b = button(label, fn);
      b.prepend(svgIcon(icon, 15));
      list.append(b);
    };
    addAction("drive", "Find a Google Drive file", () => googleSearch(false));
    if (has("write-selected-sheet")) addAction("sheets", "Reserve an empty spreadsheet row", () => attachGoogle("sheet-target", ""));
    addAction("calendar", "Select Calendar availability", () => attachGoogle("calendar", ""));
    if (state.caps.gmail_enabled) addAction("gmail", "Find a Gmail message or attachment", () => googleSearch(true));

    const attached = node("ul", "", "sources-list");
    for (const source of sources) {
      const li = node("li");
      li.append(node("strong", source.alias.replace(/^google-selected-/, "")),
        node("span", ({
          "sheet-target": "Reserved row", docs: "Google Docs", drive: "Drive file", gmail: "Gmail message",
          sheets: "Spreadsheet", calendar: "Calendar availability",
        }[source.kind] || "Connected source"), "app-status-tag"));
      attached.append(li);
    }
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
  form.elements.alias.pattern = "[a-zA-Z][a-zA-Z0-9\\-]{0,30}";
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

/* Command Palette (Ctrl+K / Cmd+K) */
let paletteIndex = 0;
let currentPaletteItems = [];

function getPaletteEntries() {
  const entries = [
    {group: "Actions", icon: "plus", label: "New conversation", meta: "Workspace", run: newChat},
    {group: "Actions", icon: "apps", label: "Connected apps", meta: "Integrations", run: () => showApps()},
    {group: "Actions", icon: "sparkle", label: "Workspace guide & shortcuts", meta: "?", run: showHelp},
    {group: "Actions", icon: "sparkle", label: "Switch to Light theme", meta: "Theme", run: () => applyTheme("light", true)},
    {group: "Actions", icon: "sparkle", label: "Switch to Dark theme", meta: "Theme", run: () => applyTheme("dark", true)},
  ];
  if (state.turns.length || state.extra.length) {
    entries.push({group: "Actions", icon: "download", label: "Export conversation (.md)", meta: "Markdown", run: exportChat});
  }
  if (isDynamic()) entries.push({group: "Actions", icon: "file", label: "Attach workspace files", meta: "Files", run: showFiles});
  if (state.caps.operator_tools?.length || state.caps.desktop_applications?.length) {
    entries.push({group: "Tools", icon: "plan", label: "Open workspace tools", meta: "Tools", run: toolMenu});
  }
  if (has("managed-file")) entries.push({group: "Tools", icon: "folder", label: "Manage workspace files", meta: "Tool", run: managedMenu});
  for (const chat of state.history.slice(0, 10)) {
    entries.push({group: "Conversations", icon: "chat", label: chat.title || "Conversation", meta: "Open chat", run: () => openChat(chat.id)});
  }
  for (const wf of state.chats.slice(0, 10)) {
    entries.push({group: "Workflows", icon: "plan", label: wf.objective || "Saved workflow", meta: `${wf.verified}/${wf.tasks}`, run: () => openRun(wf.id, true)});
  }
  return entries;
}

function renderPalette() {
  const q = el("palette-input").value.trim().toLowerCase();
  const all = getPaletteEntries();
  currentPaletteItems = q ? all.filter((e) => e.label.toLowerCase().includes(q) || e.group.toLowerCase().includes(q)) : all;
  if (paletteIndex >= currentPaletteItems.length) paletteIndex = 0;

  const list = el("palette-list");
  list.replaceChildren();
  if (!currentPaletteItems.length) {
    list.append(node("p", "No matching commands or history.", "history-empty"));
    return;
  }
  let lastGroup = "";
  currentPaletteItems.forEach((entry, idx) => {
    if (entry.group !== lastGroup) {
      lastGroup = entry.group;
      list.append(node("div", lastGroup, "palette-group"));
    }
    const btn = node("button", "", "palette-item" + (idx === paletteIndex ? " is-selected" : ""));
    btn.type = "button";
    btn.setAttribute("role", "option");
    btn.setAttribute("aria-selected", String(idx === paletteIndex));
    btn.append(svgIcon(entry.icon, 15), node("span", entry.label), node("span", entry.meta, "palette-item-meta"));
    btn.addEventListener("click", () => { closePalette(); entry.run(); });
    list.append(btn);
  });
}

function openPalette() {
  if (state.busy) return;
  paletteIndex = 0;
  el("palette-input").value = "";
  renderPalette();
  if (!el("palette").open) el("palette").showModal();
  el("palette-input").focus();
}

function closePalette() {
  if (el("palette").open) el("palette").close();
}

/* Event Bindings & Boot */
initTheme();
initSidebar();

el("open-palette").addEventListener("click", openPalette);
el("close-palette").addEventListener("click", closePalette);
el("palette").addEventListener("click", (event) => { if (event.target === el("palette")) closePalette(); });
el("palette-input").addEventListener("input", () => { paletteIndex = 0; renderPalette(); });
el("palette-input").addEventListener("keydown", (event) => {
  if (!currentPaletteItems.length) return;
  if (event.key === "ArrowDown") {
    event.preventDefault();
    paletteIndex = (paletteIndex + 1) % currentPaletteItems.length;
    renderPalette();
  } else if (event.key === "ArrowUp") {
    event.preventDefault();
    paletteIndex = (paletteIndex - 1 + currentPaletteItems.length) % currentPaletteItems.length;
    renderPalette();
  } else if (event.key === "Enter") {
    event.preventDefault();
    const chosen = currentPaletteItems[paletteIndex];
    closePalette();
    chosen?.run();
  }
});

el("history-filter").addEventListener("input", (event) => {
  state.filter = event.target.value;
  renderHistory();
});
el("view-steps-list").addEventListener("click", () => setStepView("list"));
el("view-steps-dag").addEventListener("click", () => setStepView("dag"));

el("close-dialog").addEventListener("click", closeDialog);
el("close-execution-pane").addEventListener("click", () => {
  if (state.busy) return;
  state.run = null;
  renderRun();
  renderChat();
  persist();
});
el("close-sidebar").addEventListener("click", () => toggleSidebar(false));
el("new-chat").addEventListener("click", newChat);
el("export-chat").addEventListener("click", exportChat);
el("help-btn").addEventListener("click", showHelp);
el("results-btn").addEventListener("click", () => perform("Loading archived evaluation…", async () => {
  const report = await api("/evaluation.json");
  const body = node("div");
  body.append(node("p", "Controlled offline evaluation of 32 developer-authored workflows across four comparison arms. These results are separate from your live runs. The assignments were purposive and the comparisons do not establish a general superiority claim."));
  const fraction = (n, d) => d ? `${n}/${d} (${(100 * n / d).toFixed(1)}%)` : "Unavailable";
  for (const row of report.rows.filter((item) => item.dimension === "overall")) {
    const section = node("section");
    const bar = node("meter");
    bar.max = row.available;
    bar.value = row.complete;
    bar.setAttribute("aria-label", `${row.arm} verified workflow completion`);
    section.append(node("h3", row.arm), bar, describe({
      workflow_completion: fraction(row.complete, row.available),
      task_completion: fraction(row.verified_tasks, row.planned_task_nodes),
      fault_recovery: fraction(row.recovered, row.fired_runs),
      progress_preserved: fraction(row.retained, row.retention_opportunities),
      intervention_required: fraction(row.intervention_required, row.available),
      duplicate_dispatches: row.duplicate_dispatches, duplicate_commits: row.duplicate_commits,
      unsafe_attempts: row.unsafe_attempts, unsafe_effects: row.unsafe_effects,
      verification_calls: row.verification_calls, tool_calls: row.total_calls,
      execution_seconds: row.elapsed_seconds.toFixed(2),
    }));
    body.append(section);
  }
  const sizes = node("details");
  sizes.append(node("summary", "Workflow size comparison"));
  for (const size of ["3", "6", "12", "20"]) {
    sizes.append(node("h3", `${size} tasks`));
    for (const row of report.rows.filter((item) => item.dimension === "size" && item.level === size)) {
      const meter = node("meter");
      meter.max = row.available;
      meter.value = row.complete;
      const label = `${row.arm}: ${fraction(row.complete, row.available)}`;
      meter.setAttribute("aria-label", label);
      const line = node("p", label + " ");
      line.append(meter);
      sizes.append(line);
    }
  }
  const evidence = node("a", "Download sanitized metrics", "artifact-download");
  evidence.href = "/evaluation.json";
  evidence.download = "workspace-agent-evaluation.json";
  const protocol = node("a", "Read the study protocol", "artifact-download");
  protocol.href = "/evaluation-protocol.md";
  protocol.target = "_blank";
  protocol.rel = "noopener";
  const provenance = node("details");
  provenance.append(node("summary", "Source and provenance"), node("p", report.source + " · " + report.revision),
    node("p", "Aggregate SHA-256 " + report.aggregate_sha256), node("p", "Package SHA-256 " + report.package_sha256),
    evidence, protocol);
  body.append(sizes, provenance);
  dialog("Research evaluation", body);
}));
el("jump-bottom").addEventListener("click", scrollEnd);
el("scroll-area").addEventListener("scroll", updateJumpButton);
el("app-rail").addEventListener("click", () => { toggleSidebar(false); showApps(); });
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

const goalInput = el("goal");
goalInput.addEventListener("input", () => {
  autoResizeComposer();
  updateCharHint();
});
goalInput.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    el("goal-form").requestSubmit();
  }
});

const composerForm = el("goal-form");
composerForm.addEventListener("submit", (event) => {
  event.preventDefault();
  if (state.busy) return;
  const value = goalInput.value.trim();
  if (!value) { goalInput.focus(); return; }
  if (state.caps.conversation && el("compose-mode").value === "chat") reviewMessage(value);
  else reviewPlan(value, true);
});

composerForm.addEventListener("dragover", (event) => {
  if (!isDynamic() || state.busy) return;
  event.preventDefault();
  composerForm.classList.add("is-dragover");
  el("drop-overlay").hidden = false;
});
composerForm.addEventListener("dragleave", (event) => {
  if (!composerForm.contains(event.relatedTarget)) {
    composerForm.classList.remove("is-dragover");
    el("drop-overlay").hidden = true;
  }
});
composerForm.addEventListener("drop", (event) => {
  composerForm.classList.remove("is-dragover");
  el("drop-overlay").hidden = true;
  if (!isDynamic() || state.busy) return;
  event.preventDefault();
  const files = [...(event.dataTransfer?.files || [])];
  if (files.length) uploadFiles(files);
});

const mainArea = el("main");
mainArea.addEventListener("dragover", (event) => {
  if (!isDynamic() || state.busy || !event.dataTransfer?.types?.includes("Files")) return;
  event.preventDefault();
  el("workspace-drop").hidden = false;
});
mainArea.addEventListener("dragleave", (event) => {
  if (!mainArea.contains(event.relatedTarget)) el("workspace-drop").hidden = true;
});
mainArea.addEventListener("drop", (event) => {
  el("workspace-drop").hidden = true;
  if (!isDynamic() || state.busy) return;
  const files = [...(event.dataTransfer?.files || [])];
  if (files.length) {
    event.preventDefault();
    uploadFiles(files);
  }
});

document.addEventListener("keydown", (event) => {
  if (el("shell").hidden) return;
  if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
    event.preventDefault();
    if (el("palette").open) closePalette();
    else openPalette();
  } else if (
    event.key === "?" &&
    !event.ctrlKey && !event.metaKey && !event.altKey &&
    !el("dialog").open && !el("palette").open &&
    !["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement?.tagName)
  ) {
    event.preventDefault();
    showHelp();
  } else if (event.key === "Escape" && el("sidebar").classList.contains("open")) {
    toggleSidebar(false);
  }
});

(async function boot() {
  wireAccounts();
  el("dictation").addEventListener("click", openDictation);
  el("boot-skeleton").hidden = false;
  el("welcome").hidden = true;
  try {
    if (!await establishSession()) return;
    storage = readUiStorage();
    if (accountSession.profile) {
      try { setDesktopCollapsed(localStorage.getItem(sidebarStorageKey()) === "1"); } catch {}
    }
    await perform("Opening workspace…", async () => {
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
  } catch (error) {
    el("account-gate").hidden = false;
    showAccountError(error.message);
  } finally {
    el("boot-skeleton").hidden = true;
  }
})();
