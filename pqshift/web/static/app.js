const token = document.querySelector('meta[name="token"]').content;
const byId = (id) => document.getElementById(id);
let state = { project: null, ai: null, ai_setup: {}, ai_login: {}, ai_triage: {}, items: [], log: [], jobs: {}, aside: [], opening: {}, milestones: null };
let selected = decodeURIComponent(location.hash.slice(1)) || null;
let polling = null;
let pollSeq = 0;
let startLoginKey = "";
let lastOpeningError = "";
let pendingDetailRender = false;

// Builds elements with text nodes only. Code and AI text must never be parsed as HTML.
function h(tag, props = {}, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children.flat().filter((c) => c !== null && c !== undefined && c !== false));
  return node;
}

function safeGoogleUrl(raw) {
  try {
    const parsed = new URL(raw);
    if (parsed.protocol !== "https:" || parsed.hostname !== "accounts.google.com") return "";
    if (parsed.username || parsed.password || parsed.port) return "";
    return parsed.href;
  } catch {
    return "";
  }
}

async function call(path, body) {
  const options = body && {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-Pqshift-Token": token },
    body: JSON.stringify(body),
  };
  let response, data;
  try {
    response = await fetch(path, options);
    data = await response.json();
  } catch {
    throw new Error("Can't reach pqshift. Check that it is still running in your terminal.");
  }
  if (!response.ok) throw new Error(data.error || `Request failed (${response.status}).`);
  return data;
}

function notify(message = "") {
  byId("notice").textContent = message;
  byId("notice").hidden = !message;
}

async function refresh() {
  try {
    state = await call("/api/state");
  } catch (error) {
    notify(error.message);
    return;
  }
  if (!state.items.some((i) => i.path === selected)) selected = state.items[0]?.path ?? null;
  if (state.opening.error && state.opening.error !== lastOpeningError) {
    lastOpeningError = state.opening.error;
    notify(state.opening.error);
  }
  render();
  watchJobs();
}

const tone = { "Fix now": "now", "Fix next": "next", Plan: "plan", Upgraded: "done" };
const milestoneTone = { Done: "done", "On track": "done", "At risk": "next", Overdue: "now" };

function loginStateKey() {
  const ai = state.ai || {};
  const setup = state.ai_setup || {};
  const login = state.ai_login || {};
  return [
    ai.provider, ai.installed, ai.logged_in, ai.account, ai.headless, ai.offer_google,
    setup.running, setup.phase, setup.error,
    login.running, login.phase, login.login_id, login.auth_url, login.code_submitted, login.error,
  ].join("|");
}

function buildLoginNodes(compact = false) {
  const ai = state.ai;
  if (!ai) return [];
  const setup = state.ai_setup || {};
  const login = state.ai_login || {};
  const statusMsg = (login.running ? login.message : setup.running ? setup.message : "") || "Working...";
  const errorMsg = login.error || setup.error || "";

  if (login.running && login.phase === "awaiting_code") {
    const url = safeGoogleUrl(login.auth_url);
    const linkBtn = url
      ? h("a", { href: url, target: "_blank", rel: "noopener noreferrer", className: "act", style: "margin-right:8px" }, "Open Google sign-in")
      : null;
    const copyBtn = url
      ? h("button", { type: "button", className: "act quiet", style: "margin-right:8px" }, "Copy link")
      : null;
    if (copyBtn) {
      copyBtn.onclick = async () => {
        try {
          await navigator.clipboard.writeText(url);
          copyBtn.textContent = "Copied";
        } catch {
          copyBtn.textContent = "Select link above";
        }
      };
    }
    const codeInput = h("input", {
      type: "text",
      placeholder: "Paste authorization code or callback URL",
      autocomplete: "off",
      spellcheck: false,
      required: true,
    });
    codeInput.dataset.role = "login-code";
    const submitBtn = h("button", { type: "submit", className: "act" }, "Submit code");
    const cancelBtn = h("button", { type: "button", className: "act quiet" }, "Cancel");
    cancelBtn.onclick = cancelGoogleLogin;
    const form = h("form", { style: "margin-top:8px" }, codeInput, submitBtn, cancelBtn);
    form.onsubmit = (event) => {
      event.preventDefault();
      submitGoogleCode(codeInput.value, login.login_id, submitBtn);
    };
    const box = [
      h("span", { className: "login-status" }, login.message || "Open Google sign-in, then paste the code or callback URL."),
      h("div", { style: "margin-top:8px" }, linkBtn, copyBtn),
      form,
    ];
    if (errorMsg) box.push(h("p", { className: "now", style: "margin-top:6px" }, errorMsg));
    return box;
  }

  if (setup.running || login.running || ai.login_running) {
    const cancelBtn = h("button", { type: "button", className: "act quiet", style: "margin-left:10px" }, "Cancel");
    cancelBtn.onclick = cancelGoogleLogin;
    return [h("span", { className: "login-status" }, statusMsg), cancelBtn];
  }

  if (ai.provider === "antigravity" && !ai.installed) {
    const btn = h("button", { type: "button", className: "act", style: "margin-right:10px" }, "Set up and Sign in with Google");
    btn.onclick = () => startGoogleLogin();
    const nodes = [btn, compact ? "Antigravity will download once and ask you to sign in." : "Sets up Antigravity once and turns on AI drafting."];
    if (errorMsg) nodes.push(h("p", { className: "now", style: "margin-top:6px" }, errorMsg));
    return nodes;
  }

  if (ai.offer_google || (ai.provider === "antigravity" && !ai.logged_in)) {
    const btn = h("button", { type: "button", className: compact ? "act" : "act quiet", style: "margin-right:10px" }, "Sign in with Google");
    btn.onclick = () => startGoogleLogin();
    const nodes = [btn];
    if (!ai.headless) {
      const codeBtn = h("button", { type: "button", className: "act quiet", style: "margin-right:10px" }, "Use sign-in link");
      codeBtn.onclick = () => startGoogleLogin(true);
      nodes.push(codeBtn);
    }
    if (ai.offer_google) nodes.push(`Using ${ai.label} for now. Sign in with Google to use Antigravity.`);
    else nodes.push(compact ? "Sign in with your Google Account to draft replacements." : "Sign in with your Google Account to turn on AI triage and drafting.");
    if (errorMsg) nodes.push(h("p", { className: "now", style: "margin-top:6px" }, errorMsg));
    return nodes;
  }

  if (ai.logged_in && !compact) {
    const who = ai.account ? `${ai.label} (${ai.account})` : ai.label;
    return [`AI ready: ${who}.`];
  }
  return [];
}

function renderAiBanner(container) {
  const ai = state.ai;
  if (!ai) { container.hidden = true; return; }
  const key = loginStateKey();
  const nodes = buildLoginNodes(false);
  if (!nodes.length) {
    startLoginKey = "";
    container.hidden = true;
    return;
  }
  container.hidden = false;
  if (key === startLoginKey) {
    const line = container.querySelector(".login-status");
    const msg = (state.ai_login?.running ? state.ai_login.message : state.ai_setup?.running ? state.ai_setup.message : "");
    if (line && msg) line.textContent = msg;
    return;
  }
  startLoginKey = key;
  container.replaceChildren(...nodes);
}

async function startGoogleLogin(noBrowser = null) {
  notify();
  try {
    state.ai_login = await call("/api/ai/login", { no_browser: noBrowser, auto_install: true });
  } catch (error) {
    notify(error.message);
  }
  startLoginKey = "";
  render();
  watchJobs();
}

async function submitGoogleCode(code, loginId, button) {
  notify();
  button.disabled = true;
  try {
    state.ai_login = await call("/api/ai/login/code", { code, login_id: loginId || "" });
  } catch (error) {
    notify(error.message);
    button.disabled = false;
    return;
  }
  startLoginKey = "";
  render();
  watchJobs();
}

async function cancelGoogleLogin() {
  notify();
  if (polling) {
    clearInterval(polling);
    polling = null;
  }
  pollSeq += 1;
  try {
    state.ai_login = await call("/api/ai/login/cancel", { login_id: state.ai_login?.login_id || "" });
    state.ai_setup = { ...state.ai_setup, running: false, error: "" };
    if (state.ai) {
      state.ai.login_running = false;
      state.ai.setup_running = false;
    }
  } catch (error) {
    notify(error.message);
  }
  startLoginKey = "";
  await refresh();
}

function render() {
  pendingDetailRender = false;
  const busy = state.opening.running;
  byId("start").hidden = busy || Boolean(state.project);
  renderAiBanner(byId("ai-start"));
  byId("working").hidden = !busy;
  byId("working").textContent = busy ? `${state.opening.message}` : "";
  byId("result").hidden = busy || !state.project;
  byId("project").textContent = busy ? "" : state.project ?? "";
  document.title = state.project && !busy ? `${state.project} | pqshift` : "pqshift";
  if (busy || !state.project) return;
  const done = state.items.filter((i) => i.upgraded).length;
  byId("headline").textContent = state.headline + (done ? ` ${done} upgraded.` : "");
  byId("note").textContent = state.note;
  byId("note").hidden = !state.note;
  renderMilestones();
  byId("queue").hidden = !state.items.length;
  byId("queue").replaceChildren(...state.items.map(queueRow));
  const item = state.items.find((i) => i.path === selected);
  byId("detail").replaceChildren(...(item ? detail(item) : [h("p", {}, "There is nothing to fix here. The lists below show what else the scan saw.")]));
  byId("aside").replaceChildren(...state.aside.filter((g) => g.rows.length).map((g) =>
    h("details", { className: "log" }, h("summary", {}, g.title), h("table", {}, g.rows.map((row) =>
      h("tr", {}, h("td", { className: "wrap" }, row.text), h("td", { className: "wrap" }, h("code", {}, row.files.slice(0, 4).join(", ")),
        row.count > 4 && ` and ${row.count - 4} more`)))))));
  renderLog();
}

function status(item) {
  if (state.jobs[item.path]?.running) return "AI is drafting";
  if (item.upgraded) return "";
  if (item.draft?.status === "ready") return "draft ready to review";
  if (item.draft?.status === "failed") return "draft failed its checks";
  return "";
}

function queueRow(item) {
  const row = h("button", { type: "button" },
    h("span", { className: `score ${tone[item.band]}` }, item.upgraded ? "✓" : String(item.score)),
    h("span", { className: "what" }, item.data),
    h("span", { className: "where" }, item.path),
    h("span", { className: "where" }, h("span", { className: tone[item.band] }, item.band), status(item) && `, ${status(item)}`));
  row.setAttribute("aria-current", item.path === selected);
  row.onclick = () => {
    selected = item.path;
    history.replaceState(null, "", `#${encodeURIComponent(selected)}`);
    state.opening.error = "";
    notify();
    render();
  };
  return row;
}

function detail(item) {
  const parts = [h("h2", {}, item.path), h("p", { className: "soft" }, item.owner === "Unassigned" ? `${item.data}.` : `${item.data}. Owner: ${item.owner}.`)];
  if (item.upgraded) {
    parts.push(h("p", { style: "margin-top:12px" }, item.findings.length
      ? `New data uses the approved algorithms. Records saved earlier still depend on ${item.algorithms.join(" and ")} until you re-encrypt or re-sign them.`
      : "New data uses the approved algorithms, and no RSA or ECC is left in this file."));
  } else {
    parts.push(h("h3", {}, "What to do"), h("p", {}, item.step), h("h3", {}, `Why it scores ${item.score} out of 100`), h("table", {}, item.parts.map((p) =>
      h("tr", {}, h("td", { className: "name" }, p.label), h("td", { className: "points" }, `${p.points} of ${p.out_of}`), h("td", {}, p.reason)))));
  }
  if (item.findings.length) {
    parts.push(h("h3", {}, item.upgraded ? "Still used to read old records" : "What the scan found"),
      h("div", { className: "scroll" }, h("table", {}, item.findings.map((f) =>
        h("tr", {}, h("td", { className: "points" }, f.file === item.path ? `Line ${f.line}` : `${f.file}, line ${f.line}`), h("td", {}, h("code", {}, f.snippet), h("br"), h("span", { className: "soft" }, f.message)))))));
  }
  return [...parts, ...draftSection(item)];
}

function draftSection(item) {
  const job = state.jobs[item.path];
  if (job?.running) {
    return [h("h3", {}, "Draft"), h("p", { id: "progress", role: "status" }, `${job.message}. This usually takes a minute or two.`)];
  }
  const out = [h("h3", {}, "Draft")];
  if (job?.error) out.push(h("p", { className: "now", style: "white-space:pre-wrap" }, job.error));
  const draft = item.draft;
  const active = draft && draft.status !== "rejected" && !(draft.status === "approved" && !item.upgraded);
  if (!active) {
    if (draft?.status === "rejected") out.push(h("p", {}, `${draft.reviewer} rejected the last draft: ${draft.reason}`));
    if (!item.draftable) return item.upgraded ? [] : [...out, h("p", {}, "This one needs a person. Follow the step above.")];
    if (!state.can_draft) {
      const loginBox = buildLoginNodes(true);
      if (state.ai?.provider === "antigravity" && loginBox.length) {
        return [...out, h("div", { className: "login-box" }, ...loginBox)];
      }
      return [...out, h("p", {}, state.ai?.message || "Drafting needs Antigravity or Claude.")];
    }
    if (state.ai?.offer_google) out.push(h("div", { className: "login-box", style: "margin-bottom:12px" }, ...buildLoginNodes(true)));
    return [...out, h("p", { style: "margin-bottom:12px" }, "AI writes the new version and pqshift checks it on a copy. Your code stays as it is until you approve."), ...draftForm(item, "Draft a replacement")];
  }

  out.push(h("p", {}, draft.summary), h("p", { className: "soft", style: "margin-top:8px" }, `Written by ${draft.written_by}`));
  for (const [title, lines] of [["Look closely at", draft.look_closely_at], ["Before release", draft.before_release]]) {
    if (lines.length) out.push(h("h3", {}, title), h("ul", {}, lines.map((l) => h("li", {}, l))));
  }
  if (draft.also.length) out.push(h("p", { style: "margin-top:12px" }, `It also changes ${draft.also.join(" and ")}.`));
  const tries = draft.attempts === 1 ? "first attempt" : `attempt ${draft.attempts}`;
  out.push(h("h3", {}, `Checks, ${tries}`), h("table", {}, draft.checks.map((c) =>
    h("tr", { className: c.passed === false ? "fail" : "" },
      h("td", { className: `points ${c.passed ? "done" : c.passed === null ? "next" : "now"}` }, c.passed ? "Pass" : c.passed === null ? "Not run" : "Fail"),
      h("td", { className: "name" }, c.name),
      h("td", {}, c.passed !== false ? c.detail : h("pre", {}, c.detail))))));
  out.push(h("h3", {}, "Changes"), diffView(draft.diff));

  if (draft.status === "approved") {
    out.push(h("h3", {}, "Decision"), h("p", {}, `${draft.reviewer} approved this on ${when(draft.decided)}.`));
    return out;
  }
  out.push(h("h3", {}, "Your decision"));
  if (draft.status === "failed") {
    out.push(h("p", { style: "margin-bottom:12px" }, "This draft failed a check, so it can't be approved."), ...draftForm(item, "Draft again"));
    return out;
  }
  out.push(decisionForm(draft));
  return out;
}

function draftForm(item, label) {
  if (!item.tests) return [draftButton(item, label)];
  const box = h("input", { type: "checkbox", checked: state.run_tests });
  return [h("label", { className: "check" }, box, h("span", {}, "Also run the project's tests: ", h("code", {}, item.tests),
    state.run_tests ? "" : ". This runs the project's code on your computer, so only tick it if you trust the project.")), draftButton(item, label, box)];
}

function draftButton(item, label, box) {
  const button = h("button", { type: "button", className: "act" }, label);
  button.onclick = async () => {
    button.disabled = true;
    notify();
    try {
      state.jobs[item.path] = await call("/api/draft", { path: item.path, run_tests: box ? box.checked : false });
    } catch (error) {
      notify(error.message);
    }
    render();
    watchJobs();
  };
  return button;
}

function decisionForm(draft) {
  const name = h("input", { name: "reviewer", autocomplete: "name", required: true });
  const reason = h("input", { name: "reason" });
  const approve = h("button", { type: "submit", className: "act" }, "Approve and apply");
  const reject = h("button", { type: "button", className: "act quiet" }, "Reject");
  const form = h("form", {}, h("label", {}, "Your name", name), approve,
    h("label", { className: "wide" }, "Reason, if you reject it", reason), reject);
  const send = async (path, body, label, button) => {
    const old = button.textContent;
    approve.disabled = reject.disabled = true;
    button.textContent = label;
    notify();
    try {
      await call(path, body);
      await refresh();
    } catch (error) {
      await refresh();
      notify(error.message);
      button.textContent = old;
      approve.disabled = reject.disabled = false;
    }
  };
  form.onsubmit = (event) => {
    event.preventDefault();
    send("/api/approve", { draft: draft.id, reviewer: name.value, sha256: draft.after_sha256 }, "Checking again, then applying", approve);
  };
  reject.onclick = () => {
    reason.required = true;
    if (form.reportValidity()) send("/api/reject", { draft: draft.id, reviewer: name.value, reason: reason.value }, "Rejecting", reject);
    reason.required = false;
  };
  return form;
}

function diffView(text) {
  const box = h("pre", { className: "diff", tabIndex: 0 }, text.split("\n").slice(2).map((line) => {
    const cls = line.startsWith("@@") || line.startsWith("--- ") || line.startsWith("+++ ")
      ? "mark"
      : line[0] === "+" ? "add" : line[0] === "-" ? "cut" : "";
    return h("div", { className: cls }, line || " ");
  }));
  box.setAttribute("aria-label", "Changes, line by line");
  return box;
}

const when = (time) => new Date(time).toLocaleString([], { dateStyle: "medium", timeStyle: "short" });

function renderMilestones() {
  const box = byId("milestones");
  const ms = state.milestones;
  if (!ms || !Array.isArray(ms.items) || !ms.items.length) {
    box.hidden = true;
    box.replaceChildren();
    return;
  }
  box.hidden = false;
  box.replaceChildren(
    h("p", { className: "soft" }, ms.notice),
    h("div", { className: "milestone-grid" }, ms.items.map((m) =>
      h("div", { className: "milestone-card" },
        h("div", { className: "milestone-head" },
          h("strong", {}, `${m.label} (${m.deadline})`),
          h("span", { className: `milestone-status ${milestoneTone[m.status] || "plan"}` }, m.status)),
        h("div", { className: "soft" }, `${m.scope}. ${m.upgraded}/${m.total} upgraded, ${m.remaining} left, ${m.days_left} days left.`))))
  );
}

function renderLog() {
  const sigLabels = { valid: ["Signed", "done"], invalid: ["Invalid signature", "now"], unsigned: ["Unsigned", "soft"] };
  byId("log-title").textContent = state.log_intact === false ? "Decision log. Warning: someone has edited it." : `Decision log (${state.log.length})`;
  byId("log").replaceChildren(...state.log.map((e) => {
    const [label, cls] = sigLabels[e.signature_status] || sigLabels.unsigned;
    return h("tr", {},
      h("td", {}, when(e.time)),
      h("td", {}, e.event),
      h("td", {}, e.path),
      h("td", {}, e.by),
      h("td", { className: "soft" }, e.model || ""),
      h("td", { className: cls }, label),
      h("td", {}, e.reason || ""));
  }));
}

// While a scan or a draft runs, update its progress line. Redraw fully only when a phase shifts or a job ends,
// so typing in any input field is preserved.
function watchJobs() {
  const running = (s) => s.opening.running || s.ai_setup?.running || s.ai_login?.running || s.ai?.login_running || s.ai_triage?.running || Object.values(s.jobs).some((j) => j.running);
  if (polling || !running(state)) return;
  const seq = ++pollSeq;
  polling = setInterval(async () => {
    let now;
    try { now = await call("/api/jobs"); } catch { return; }
    if (seq !== pollSeq || !polling) return;
    const prevKey = loginStateKey();
    const wasOpening = state.opening.running;
    const wasSetup = state.ai_setup?.running;
    const wasLogin = state.ai_login?.running || state.ai?.login_running;
    const wasTriage = state.ai_triage?.running;
    const ended = (wasOpening && !now.opening.running)
      || (wasSetup && !now.ai_setup?.running)
      || (wasLogin && !now.ai_login?.running)
      || (wasTriage && !now.ai_triage?.running)
      || Object.keys(now.jobs).some((p) => state.jobs[p]?.running && !now.jobs[p].running);
    Object.assign(state, now);
    const nextKey = loginStateKey();
    if (state.opening.running) byId("working").textContent = state.opening.message;
    const line = byId("progress");
    if (line && now.jobs[selected]) line.textContent = `${now.jobs[selected].message}. This usually takes a minute or two.`;
    for (const el of document.querySelectorAll(".login-status")) {
      const msg = now.ai_login?.running ? now.ai_login.message : now.ai_setup?.running ? now.ai_setup.message : "";
      if (msg) el.textContent = msg;
    }

    const active = document.activeElement;
    const typingInDetail = active && byId("detail").contains(active) && active.tagName === "INPUT" && active.dataset.role !== "login-code";
    const typingInCode = active && active.dataset?.role === "login-code";

    if (ended || !running(now)) {
      clearInterval(polling);
      polling = null;
      pollSeq += 1;
      if (wasOpening && now.opening.error) {
        lastOpeningError = now.opening.error;
        notify(now.opening.error);
      }
      if (typingInDetail) {
        if (now.ai_login?.error) notify(now.ai_login.error);
        const fresh = await call("/api/state").catch(() => null);
        if (fresh) {
          state = fresh;
          renderAiBanner(byId("ai-start"));
          byId("queue").replaceChildren(...state.items.map(queueRow));
          renderLog();
          pendingDetailRender = true;
        }
        watchJobs();
      } else {
        await refresh();
      }
      return;
    }

    if (prevKey !== nextKey && !typingInCode) {
      if (typingInDetail) {
        renderAiBanner(byId("ai-start"));
      } else {
        render();
      }
    }
  }, 1000);
}

async function openProject(target) {
  notify();
  lastOpeningError = "";
  try {
    state.opening = await call("/api/open", { target });
    selected = null;
  } catch (error) {
    notify(error.message);
  }
  render();
  watchJobs();
}

byId("open").onsubmit = (event) => {
  event.preventDefault();
  openProject(byId("target").value);
};
for (const button of document.querySelectorAll("[data-target]")) button.onclick = () => openProject(button.dataset.target);

byId("detail").addEventListener("focusout", (event) => {
  if (pendingDetailRender && (!event.relatedTarget || !byId("detail").contains(event.relatedTarget))) {
    pendingDetailRender = false;
    render();
  }
});

refresh();