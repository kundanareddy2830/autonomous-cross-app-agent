"use strict";
let accountSession = {accounts: false};
let registering = false;
const accountEvents = typeof BroadcastChannel === "function" ? new BroadcastChannel("workspace-account") : null;

function accountHeaders() {
  return accountSession.csrf ? {"X-Workspace-CSRF": accountSession.csrf} : {};
}

function showAccountError(message) {
  el("account-feedback").textContent = message;
}

function switchAuthMode(value) {
  registering = value;
  el("account-title").textContent = value ? "Create your workspace account" : "Sign in to your workspace";
  el("account-name-label").hidden = !value;
  el("account-name").required = value;
  el("account-submit").textContent = value ? "Create account" : "Sign in";
  el("account-switch").textContent = value ? "Use an existing account" : "Create an account";
  el("account-password").value = "";
  el("account-password").autocomplete = value ? "new-password" : "current-password";
  el("account-password").minLength = value ? 12 : 0;
  showAccountError("");
}

function refreshAccount(profile) {
  if (!profile) return;
  el("profile-name").textContent = profile.name;
  el("profile-initials").textContent = profile.name.split(/\s+/).slice(0, 2).map((part) => Array.from(part)[0]).join("").toUpperCase();
  el("account-menu").hidden = false;
  el("welcome-title").textContent = "Welcome, " + profile.name;
  applyTheme(profile.theme);
}

async function establishSession() {
  accountSession = await api("/api/session");
  if (accountSession.accounts && !accountSession.profile) {
    el("account-gate").hidden = false;
    el("account-email").focus();
    return false;
  }
  el("shell").hidden = false;
  if (accountSession.profile) refreshAccount(accountSession.profile);
  return true;
}

async function updateAccountTheme(theme) {
  const saved = accountSession.profile;
  if (!saved || saved.theme === theme) return;
  try {
    accountSession = await api("/api/profile", {name: saved.name, theme});
  } catch (error) {
    applyTheme(saved.theme);
    notice(error.message);
  }
}

function accountSettings() {
  const profile = accountSession.profile;
  if (!profile) return;
  const form = node("form");
  formField(form, "name", "Display name", {value: profile.name, max: 64});
  formField(form, "theme", "Appearance", {value: profile.theme, choices: [["system", "System"], ["light", "Light"], ["dark", "Dark"]]});
  const save = node("button", "Save profile", "primary");
  save.type = "submit";
  form.append(save);
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    const data = Object.fromEntries(new FormData(form));
    closeDialog();
    perform("Saving profile…", async () => {
      accountSession = await api("/api/profile", data);
      refreshAccount(accountSession.profile);
      toast("Profile updated");
    });
  });
  dialog("Profile settings", node("p", profile.email), form,
    button("Change password", openPasswordChange), button("Connected applications", () => showApps()),
    button("Sign out", () => {
      closeDialog();
      perform("Signing out…", async () => {
        await api("/api/logout", {});
        accountEvents?.postMessage("session-changed");
        location.reload();
      });
    }));
}

function openPasswordChange() {
  const form = simpleForm("Change password", "This signs out other sessions for your account.",
    [["current", "Current password", {type: "password", max: 128}],
     ["password", "New password", {type: "password", max: 128}]], "Update password", (data) => {
      form.reset();
      closeDialog();
      perform("Updating password…", async () => {
        accountSession = await api("/api/password", data);
        accountEvents?.postMessage("session-changed");
        toast("Password updated");
      });
    });
  form.elements.current.autocomplete = "current-password";
  form.elements.password.autocomplete = "new-password";
  form.elements.password.minLength = 12;
}

function wireAccounts() {
  accountEvents?.addEventListener("message", () => location.reload());
  el("account-switch").addEventListener("click", () => switchAuthMode(!registering));
  el("account-theme").addEventListener("click", () => applyTheme(document.documentElement.dataset.theme === "dark" ? "light" : "dark"));
  el("account-show-password").addEventListener("click", () => {
    const input = el("account-password");
    const visible = input.type === "password";
    input.type = visible ? "text" : "password";
    el("account-show-password").textContent = visible ? "Hide password" : "Show password";
    el("account-show-password").setAttribute("aria-pressed", String(visible));
  });
  el("account-menu").addEventListener("click", accountSettings);
  el("account-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const controls = [...el("account-gate").querySelectorAll("button")];
    controls.forEach((item) => { item.disabled = true; });
    showAccountError(registering ? "Creating account…" : "Signing in…");
    const payload = {email: el("account-email").value, password: el("account-password").value};
    if (registering) payload.name = el("account-name").value;
    try {
      await api(registering ? "/api/register" : "/api/login", payload);
      el("account-password").value = "";
      accountEvents?.postMessage("session-changed");
      location.reload();
    } catch (error) {
      el("account-password").value = "";
      showAccountError(error.message);
      controls.forEach((item) => { item.disabled = false; });
      el("account-password").focus();
    }
  });
}

function conversationOptions(chat) {
  const rename = () => simpleForm("Rename conversation", "", [["title", "Conversation title", {value: chat.title, max: 80}]],
    "Save title", ({title}) => {
      closeDialog();
      perform("Renaming conversation…", async () => {
        const updated = await api("/api/conversation/rename", {id: chat.id, title});
        chat.title = updated.title;
        renderChat();
      });
    });
  const remove = () => dialog("Delete this conversation?", node("p", chat.title),
    node("p", "This removes the conversation and its messages. Saved workflows, approvals, evidence and files remain available."),
    button("Keep conversation", closeDialog),
    button("Delete conversation", () => {
      closeDialog();
      perform("Deleting conversation…", async () => {
        await api("/api/conversation/delete", {id: chat.id, confirmed: true});
        state.history = state.history.filter((item) => item.id !== chat.id);
        if (Array.isArray(storage.history)) storage.history = storage.history.filter((item) => item?.id !== chat.id);
        if (state.active === chat.id) {
          state.active = null;
          state.turns = [];
          state.extra = [];
        }
        persist();
        renderChat();
        toast("Conversation deleted");
      });
    }, "primary"));
  dialog("Conversation options", button("Rename", rename), button("Delete", remove));
}
