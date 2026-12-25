const token = document.querySelector('meta[name="token"]').content;
const byId = (id) => document.getElementById(id);
let state = { items: [], log: [], jobs: {} };
let selected = decodeURIComponent(location.hash.slice(1)) || null;
let polling = null;

// Builds elements with text nodes only. Code and AI text must never be parsed as HTML.
function h(tag, props = {}, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children.flat().filter((c) => c !== null && c !== undefined && c !== false));
  return node;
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
  render();
  watchJobs();
}

const tone = { "Fix now": "now", "Fix next": "next", Plan: "plan", Upgraded: "done" };

function render() {
  const open = state.items.filter((i) => !i.upgraded).length;
  const done = state.items.length - open;
  byId("counts").textContent = `${open} to fix, ${done} upgraded`;
  byId("queue").replaceChildren(...state.items.map(queueRow));
  const item = state.items.find((i) => i.path === selected);
  byId("detail").replaceChildren(...(item ? detail(item) : [h("p", {}, "The scan found no RSA or ECC in this project.")]));
  renderLog();
}

function status(item) {
  if (state.jobs[item.path]?.running) return "Claude is drafting";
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
    notify();
    render();
  };
  return row;
}

function detail(item) {
  const parts = [h("h2", {}, item.path), h("p", { className: "soft" }, `${item.data}. Owner: ${item.owner}.`)];
  if (item.upgraded) {
    parts.push(h("p", { style: "margin-top:12px" }, item.findings.length
      ? `New data uses the approved algorithms. Records saved earlier still depend on ${item.algorithms.join(" and ")} until you re-encrypt or re-sign them.`
      : "New data uses the approved algorithms, and no RSA or ECC is left in this file."));
  } else {
    parts.push(h("h3", {}, `Why it scores ${item.score} out of 100`), h("table", {}, item.parts.map((p) =>
      h("tr", {}, h("td", { className: "name" }, p.label), h("td", { className: "points" }, `${p.points} of ${p.out_of}`), h("td", {}, p.reason)))));
  }
  if (item.findings.length) {
    parts.push(h("h3", {}, item.upgraded ? "Still used to read old records" : "What the scan found"),
      h("div", { className: "scroll" }, h("table", {}, item.findings.map((f) =>
        h("tr", {}, h("td", { className: "points" }, `Line ${f.line}`), h("td", {}, h("code", {}, f.snippet), h("br"), h("span", { className: "soft" }, f.message)))))));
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
    if (!item.draftable) return item.upgraded ? [] : [...out, h("p", {}, "This file isn't Python, so it needs a manual fix.")];
    return [...out, h("p", { style: "margin-bottom:12px" }, "Claude writes the new version and pqshift tests it on a copy. Your code stays as it is until you approve."), draftButton(item, "Draft a replacement")];
  }

  out.push(h("p", {}, draft.summary));
  for (const [title, lines] of [["Look closely at", draft.look_closely_at], ["Before release", draft.before_release]]) {
    if (lines.length) out.push(h("h3", {}, title), h("ul", {}, lines.map((l) => h("li", {}, l))));
  }
  const tries = draft.attempts === 1 ? "first attempt" : `attempt ${draft.attempts}`;
  out.push(h("h3", {}, `Checks, ${tries}`), h("table", {}, draft.checks.map((c) =>
    h("tr", { className: c.passed ? "" : "fail" },
      h("td", { className: `points ${c.passed ? "done" : "now"}` }, c.passed ? "Pass" : "Fail"),
      h("td", { className: "name" }, c.name),
      h("td", {}, c.passed ? c.detail : h("pre", {}, c.detail))))));
  out.push(h("h3", {}, "Changes"), diffView(draft.diff));

  if (draft.status === "approved") {
    out.push(h("h3", {}, "Decision"), h("p", {}, `${draft.reviewer} approved this on ${when(draft.decided)}.`));
    return out;
  }
  out.push(h("h3", {}, "Your decision"));
  if (draft.status === "failed") {
    out.push(h("p", { style: "margin-bottom:12px" }, "This draft failed a check, so it can't be approved."), draftButton(item, "Draft again"));
    return out;
  }
  out.push(decisionForm(draft));
  return out;
}

function draftButton(item, label) {
  const button = h("button", { type: "button", className: "act" }, label);
  button.onclick = async () => {
    button.disabled = true;
    notify();
    try {
      state.jobs[item.path] = await call("/api/draft", { path: item.path });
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
    send("/api/approve", { draft: draft.id, reviewer: name.value, sha256: draft.after_sha256 }, "Testing again, then applying", approve);
  };
  reject.onclick = () => {
    reason.required = true;
    if (form.reportValidity()) send("/api/reject", { draft: draft.id, reviewer: name.value, reason: reason.value }, "Rejecting", reject);
    reason.required = false;
  };
  return form;
}

function diffView(text) {
  const box = h("pre", { className: "diff", tabIndex: 0 }, text.split("\n").slice(2).map((line) =>
    h("div", { className: line.startsWith("@@") ? "mark" : line[0] === "+" ? "add" : line[0] === "-" ? "cut" : "" }, line || " ")));
  box.setAttribute("aria-label", "Changes, line by line");
  return box;
}

const when = (time) => new Date(time).toLocaleString([], { dateStyle: "medium", timeStyle: "short" });

function renderLog() {
  byId("log-title").textContent = state.log_intact === false ? "Decision log. Warning: someone has edited it." : `Decision log (${state.log.length})`;
  byId("log").replaceChildren(...state.log.map((e) =>
    h("tr", {}, h("td", {}, when(e.time)), h("td", {}, e.event), h("td", {}, e.path), h("td", {}, e.by), h("td", {}, e.reason || ""))));
}

// While Claude is drafting, update the progress line. Redraw fully only when a job ends,
// so typing in another file's form is never interrupted for long.
function watchJobs() {
  if (polling || !Object.values(state.jobs).some((j) => j.running)) return;
  polling = setInterval(async () => {
    let jobs;
    try { jobs = await call("/api/jobs"); } catch { return; }
    const ended = Object.keys(jobs).some((p) => state.jobs[p]?.running && !jobs[p].running);
    state.jobs = jobs;
    const line = byId("progress");
    if (line && jobs[selected]) line.textContent = `${jobs[selected].message}. This usually takes a minute or two.`;
    if (ended) {
      clearInterval(polling);
      polling = null;
      const typing = byId("detail").contains(document.activeElement) && document.activeElement.tagName === "INPUT";
      if (typing) {
        const fresh = await call("/api/state").catch(() => null);
        if (fresh) { state = fresh; byId("queue").replaceChildren(...state.items.map(queueRow)); renderLog(); }
        watchJobs();
      } else await refresh();
    }
  }, 1500);
}

refresh();
