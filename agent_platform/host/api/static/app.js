"use strict";

const byId = (id) => document.getElementById(id);

function clear(el) {
  while (el.firstChild) el.removeChild(el.firstChild);
}

function setSignedInUI(signedIn) {
  byId("login-token").classList.toggle("hidden", signedIn);
  byId("login-btn").classList.toggle("hidden", signedIn);
  byId("logout-btn").classList.toggle("hidden", !signedIn);
  byId("preset").classList.toggle("hidden", !signedIn);
}

function clearPanels() {
  for (const id of ["tasks", "approvals", "activity", "skills", "preset"]) {
    clear(byId(id));
  }
}

function makeCard(title, detail, badgeText) {
  const card = document.createElement("div");
  card.className = "card";
  const head = document.createElement("div");
  const strong = document.createElement("strong");
  strong.textContent = title;
  head.appendChild(strong);
  if (badgeText) {
    const badge = document.createElement("span");
    badge.className = "badge";
    badge.textContent = badgeText;
    head.appendChild(badge);
  }
  const body = document.createElement("div");
  body.className = "muted";
  body.textContent = detail;
  card.appendChild(head);
  card.appendChild(body);
  return card;
}

function makeEmptyHint(text) {
  const el = document.createElement("div");
  el.className = "muted";
  el.textContent = text;
  return el;
}

async function refreshAll() {
  const [tasksRes, approvalsRes, activityRes, skillsRes, presetsRes] = await Promise.all([
    fetch("/api/tasks"),
    fetch("/api/approvals/pending"),
    fetch("/api/activity"),
    fetch("/api/skills"),
    fetch("/api/presets"),
  ]);
  if (tasksRes.status === 401) {
    setSignedInUI(false);
    clearPanels();
    byId("status").textContent = "Enter your access token above to sign in.";
    return;
  }

  setSignedInUI(true);

  const tasksData = await tasksRes.json();
  const tasksEl = byId("tasks");
  clear(tasksEl);
  if (tasksData.tasks.length === 0) {
    tasksEl.appendChild(makeEmptyHint("No saved tasks yet."));
  } else {
    for (const t of tasksData.tasks) {
      tasksEl.appendChild(makeCard(t.title, `${t.timezone} · v${t.version}`, t.status));
    }
  }

  const appData = await approvalsRes.json();
  const appEl = byId("approvals");
  clear(appEl);
  if (appData.pending.length === 0) {
    appEl.appendChild(makeEmptyHint("Nothing waiting for approval."));
  } else {
    for (const a of appData.pending) {
      const card = makeCard(
        `${a.tool_name} (${a.account_id})`,
        `source: ${a.sources.join(", ")} · expires: ${a.expires_at} · ${JSON.stringify(a.args)}`,
        `rev ${a.revision}`,
      );
      const actions = document.createElement("div");
      actions.className = "card-actions";
      for (const decision of ["approve", "decline"]) {
        const btn = document.createElement("button");
        btn.textContent = decision === "approve" ? "Approve" : "Decline";
        btn.type = "button";
        if (decision === "approve") btn.className = "primary";
        btn.addEventListener("click", async () => {
          const res = await fetch(`/api/approvals/${encodeURIComponent(a.approval_id)}/decide`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ expected_revision: a.revision, decision }),
          });
          const data = await res.json();
          byId("status").textContent = data.result
            ? data.result.reply
            : data.detail || "Decision updated.";
          await refreshAll();
        });
        actions.appendChild(btn);
      }
      card.appendChild(actions);
      appEl.appendChild(card);
    }
  }

  const actData = await activityRes.json();
  const actEl = byId("activity");
  clear(actEl);
  if (actData.activity.length === 0) {
    actEl.appendChild(makeEmptyHint("No activity receipts yet."));
  } else {
    for (const item of actData.activity) {
      actEl.appendChild(
        makeCard(item.message, `${item.reason} · ${item.created_at}`, item.state),
      );
    }
  }

  const skData = await skillsRes.json();
  const skEl = byId("skills");
  clear(skEl);
  if (skData.skills.length === 0) {
    skEl.appendChild(makeEmptyHint("No skills installed."));
  } else {
    for (const s of skData.skills) {
      skEl.appendChild(
        makeCard(
          `${s.id} ${s.version}`,
          `agents: ${s.enabled_for_agents.join(", ") || "none"} · scripts: disabled`,
          "0 perms",
        ),
      );
    }
  }

  const prData = await presetsRes.json();
  const prEl = byId("preset");
  clear(prEl);
  for (const p of prData.available) {
    const opt = document.createElement("option");
    opt.value = p.preset_id;
    opt.textContent = p.label;
    opt.selected = p.preset_id === prData.active.preset_id;
    prEl.appendChild(opt);
  }
}

async function signIn() {
  const input = byId("login-token");
  const token = input.value.trim();
  if (!token) return;
  input.value = "";
  const res = await fetch("/api/auth/login", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ token }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    byId("status").textContent = err.detail || "Sign-in failed.";
    return;
  }
  byId("status").textContent = "Signed in. Try sending a preview or execute request.";
  await refreshAll();
}

async function signOut() {
  await fetch("/api/auth/logout", { method: "POST" });
  await refreshAll();
}

async function sendRequest() {
  const text = byId("task-text").value.trim();
  const key = byId("req-key").value.trim() || `web-${Date.now()}`;
  const mode = byId("mode").value;
  if (!text) return;
  const res = await fetch("/api/requests", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ version: "1", text, request_key: key, timezone: "Asia/Kolkata", mode }),
  });
  const data = await res.json();
  byId("status").textContent = data.result ? data.result.reply : data.message || data.detail;
  await refreshAll();
}

byId("login-btn").addEventListener("click", signIn);
byId("logout-btn").addEventListener("click", signOut);
byId("send-btn").addEventListener("click", sendRequest);

byId("login-token").addEventListener("keydown", (e) => {
  if (e.key === "Enter") signIn();
});
byId("task-text").addEventListener("keydown", (e) => {
  if (e.key === "Enter") sendRequest();
});

byId("preset").addEventListener("change", async (e) => {
  await fetch("/api/presets/life-agent", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ preset_id: e.target.value, tone: "default" }),
  });
});

refreshAll();
