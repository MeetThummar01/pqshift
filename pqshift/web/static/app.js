import { aiButton, aiPanel, signingIn } from "./ai.js";
import { draw, h, icons, rich } from "./dom.js";
import { clock, nowBar, stepName, timeline, total } from "./steps.js";

const page = document.body.dataset;
const byId = (id) => document.getElementById(id);
const BLANK = { project: null, ai: null, ai_setup: {}, ai_login: {}, ai_triage: {}, items: [], log: [], jobs: {}, approving: {}, aside: [], opening: {}, milestones: null };

let state = null; // what the server last said
const ui = { selected: decodeURIComponent(location.hash.slice(1)) || null, view: "file", list: false, notice: "", target: "", name: "", tests: {}, rejecting: "", sending: "", copied: "" };
let timer = null;
let misses = 0;

// Talking to the server

async function call(path, body) {
  const options = body && {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-Pqshift-Token": page.token },
    body: JSON.stringify(body),
  };
  let response, data;
  try {
    response = await fetch(path, options);
    data = await response.json();
  } catch {
    throw new Error("Can't reach pqshift. Check that it is still running.");
  }
  if (!response.ok) throw new Error(data.error || `Request failed (${response.status}).`);
  return data;
}

const isBusy = (now) => now.opening.running || signingIn(now) || now.ai_triage?.running
  || Object.values(now.jobs).some((job) => job.running) || Object.keys(now.approving || {}).length > 0;

async function refresh() {
  try {
    state = { ...BLANK, ...(await call("/api/state")) };
    ui.notice = ui.notice.startsWith("Can't reach") ? "" : ui.notice;
  } catch (error) {
    ui.notice = error.message;
  }
  render();
  follow();
}

// While something runs, ask how far it is. When something ends, load everything again.
function follow() {
  if (timer || !state || !(isBusy(state) || ui.sending === "approve")) return;
  timer = setTimeout(async () => {
    let now;
    try {
      now = await call("/api/jobs");
      if (misses) ui.notice = "";
      misses = 0;
    } catch (error) {
      misses += 1;
      if (misses === 3) ui.notice = error.message;
      timer = null;
      render();
      follow();
      return;
    }
    timer = null;
    const ended = (state.opening.running && !now.opening.running)
      || (signingIn(state) && !signingIn(now))
      || (state.ai_triage?.running && !now.ai_triage?.running)
      || Object.keys(state.jobs).some((path) => state.jobs[path].running && !now.jobs[path]?.running)
      || Object.keys(state.approving).some((path) => !now.approving[path]);
    const failed = state.opening.running && now.opening.error;
    Object.assign(state, now);
    if (failed && state.project) ui.notice = now.opening.error;
    if (ended) return refresh();
    render();
    follow();
  }, 800);
}

/** Do something the person asked for, and say so if it fails. */
async function attempt(kind, work) {
  ui.notice = "";
  ui.sending = kind;
  render();
  follow();
  let worked = true;
  try {
    await work();
  } catch (error) {
    ui.notice = error.message;
    worked = false;
  }
  ui.sending = "";
  await refresh();
  return worked;
}

const act = {
  get sending() { return ui.sending; },
  chooseAi: (provider) => attempt("ai", () => call("/api/ai/choose", { provider })),
  startLogin: (provider, noBrowser) => attempt("login", () => call("/api/ai/login", { provider, no_browser: noBrowser, auto_install: true })),
  submitCode: (code, loginId) => attempt("code", () => call("/api/ai/login/code", { code, login_id: loginId || "" })),
  cancelLogin: () => attempt("cancel", () => call("/api/ai/login/cancel", { login_id: state.ai_login?.login_id || "" })),
  get copied() { return ui.copied; },
  async copy(text) {
    try {
      await navigator.clipboard.writeText(text);
      Object.assign(ui, { copied: text, notice: "" });
    } catch {
      ui.notice = "Your browser didn't allow copying. Right-click the sign-in button and copy its link instead.";
    }
    render();
  },
};

function openProject(target) {
  closePopovers();
  Object.assign(ui, { selected: null, view: "file", target, rejecting: "" });
  history.replaceState(null, "", location.pathname);
  attempt("open", () => call("/api/open", { target }));
}

// Small helpers

const when = (time) => new Date(time).toLocaleString([], { dateStyle: "medium", timeStyle: "short" });
const day = (iso) => new Date(`${iso}T12:00`).toLocaleDateString([], { day: "numeric", month: "short", year: "numeric" });
const count = (n, one, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;
const closePopovers = () => document.querySelectorAll("[popover]:popover-open").forEach((box) => box.hidePopover());
const fold = (key, title, ...kids) => h("details", { key }, h("summary", {}, title), ...kids);
const lines = (list) => h("ul", { class: "plain-list" }, list.map((line) => h("li", {}, rich(line))));

function shortName(target) {
  const parts = String(target || "").replace(/\.git$/, "").split(/[\\/]+/).filter(Boolean);
  return /github\.com/.test(target) ? parts.slice(-2).join("/") : parts.at(-1) || "the project";
}

const liveDraft = (item) => {
  const draft = item.draft;
  return draft && draft.status !== "rejected" && !(draft.status === "approved" && !item.upgraded) ? draft : null;
};

/** Where a file is: working, you (someone has to act), done, or todo. */
function place(item) {
  if (state.jobs[item.path]?.running || state.approving[item.path]) return "working";
  if (item.upgraded) return "done";
  if (state.jobs[item.path]?.error || liveDraft(item)) return "you";
  return "todo";
}

// Top bar

function drawTop() {
  const name = state.opening.running ? shortName(state.opening.target) : state.project;
  byId("project-button").hidden = !state.project || state.opening.running;
  draw(byId("project-name"), h("span", {}, name || ""));
  draw(byId("ai-button"), h("span", { class: "with-icon" }, aiButton(state)));
  byId("menu-button").hidden = !state.project || state.opening.running;
  draw(byId("project-pop"), [h("h2", {}, "Open another project"), openForm("pop"), h("p", { class: "soft" }, "Drafts and decisions of this one are kept.")]);
  draw(byId("ai-pop"), aiPanel(state, act, "pop"));
  const others = state.aside.reduce((sum, group) => sum + group.rows.length, 0);
  draw(byId("menu-pop"), [
    h("a", { href: "/plan.md", download: "" }, "Download the plan"),
    h("button", { type: "button", onclick: () => show("log") }, state.log_intact === false ? "Decision log: someone has edited it" : `Decision log (${state.log.length})`),
    others > 0 && h("button", { type: "button", onclick: () => show("other") }, `Other things the scan saw (${others})`),
  ]);
  byId("menu-button").classList.toggle("warn", state.log_intact === false);
}

function show(view) {
  closePopovers();
  ui.view = view;
  render();
  scrollTo(0, 0);
}

function openForm(where) {
  const quick = [
    page.workspace && ["Open /workspace", page.workspace],
    page.sample && ["Try the sample bank", page.sample],
    ["Try open-bank-oss", "https://github.com/JiRaska/open-bank-oss"],
  ].filter(Boolean);
  return h("form", { key: `open-${where}`, class: "open-form", onsubmit: (event) => {
    event.preventDefault();
    openProject(event.target.elements.target.value.trim());
  } },
  h("label", { for: `target-${where}` }, "Folder or GitHub link"),
  h("div", { class: "field" },
    h("input", { id: `target-${where}`, name: "target", autocomplete: "off", spellcheck: "false", required: true, placeholder: page.inDocker ? "https://github.com/owner/project" : "C:\\code\\bank or https://github.com/owner/project" }),
    h("button", { type: "submit", class: "pri" }, "Scan it")),
  h("div", { class: "buttons" }, quick.map(([label, target]) => h("button", { type: "button", class: "sec", onclick: () => openProject(target) }, label))));
}

// Start and opening

function startScreen() {
  const failed = state.opening.error;
  return h("main", { key: "start", class: "alone" },
    h("h1", {}, "Find the encryption a quantum computer could break"),
    h("p", { class: "lead" }, "pqshift scans a project, ranks what to fix first, and has AI draft each fix. Your code only changes when you approve."),
    failed && h("div", { class: "box bad", role: "alert" }, h("strong", {}, `Could not open ${shortName(state.opening.target)}`), h("p", { class: "output" }, failed)),
    openForm("start"),
    page.inDocker && h("p", { class: "soft" }, "pqshift runs in Docker, so it can open your mounted folder (/workspace) or any GitHub link."),
    h("section", { class: "ai-inline" }, aiPanel(state, act, "start")));
}

function openingScreen() {
  const steps = state.opening.steps || [];
  return h("main", { key: "opening", class: "alone" },
    h("h1", {}, `Opening ${shortName(state.opening.target)}`), nowBar(steps), timeline(steps));
}

// The list on the left

function row(item, icon) {
  const job = state.jobs[item.path];
  const steps = state.approving[item.path] || job?.steps || [];
  const live = steps.find((step) => step.state === "live");
  const draft = liveDraft(item);
  const says = icon === "live" ? (live ? stepName(live) : "Starting")
    : icon === "wait" || icon === "ok" ? "" : job?.error ? "AI stopped" : draft?.status === "failed" ? "The draft failed a check" : "Ready for your review";
  return h("button", { key: item.path, type: "button", class: "row", "aria-current": item.path === ui.selected && ui.view === "file" ? "true" : null, onclick: () => pick(item.path) },
    icons[icon](), h("span", {}, h("strong", {}, item.data), h("small", {}, item.path), says && h("small", { class: `says ${icon}` }, says)));
}

function pick(path) {
  const moved = path !== ui.selected || ui.view !== "file";
  Object.assign(ui, { selected: path, view: "file", list: false, notice: "", rejecting: "" });
  history.replaceState(null, "", `#${encodeURIComponent(path)}`);
  render();
  if (moved) scrollTo(0, 0);
}

function groups() {
  const found = { you: [], working: [], todo: [], done: [] };
  for (const item of state.items) found[place(item)].push(item);
  return found;
}

function sidebar() {
  const { you, working, todo, done } = groups();
  const group = (key, title, items, cls) => items.length > 0 && h("section", { key },
    h("h2", { class: cls }, title, h("span", {}, items.length)),
    items.map((item) => row(item, cls === "you" && (state.jobs[item.path]?.error || item.draft?.status === "failed") ? "bad" : { you: "you", live: "live", done: "ok" }[cls] || "wait")));
  const all = state.items.length;
  const ms = state.milestones;
  const summary = [you.length && `${you.length} need${you.length === 1 ? "s" : ""} you`, working.length && `${working.length} in progress`, `${todo.length} to fix`].filter(Boolean).join(", ");
  return h("nav", { key: "list", class: ui.list ? "list open" : "list", "aria-label": "Files" },
    h("button", { type: "button", class: "list-toggle", "aria-expanded": String(ui.list), onclick: () => { ui.list = !ui.list; render(); } },
      h("span", {}, h("strong", {}, "All files"), h("small", {}, summary)), h("span", { class: "chevron" })),
    h("div", { class: "groups" },
      state.ai_triage?.running && h("p", { class: "with-icon triage", role: "status" }, icons.live(), state.ai_triage.message || "AI is reading the files"),
      group("you", "Needs you", you, "you"), group("working", "AI is working", working, "live"),
      group("todo", "To fix, most urgent first", todo, ""), group("done", "Upgraded", done, "done"),
      all > 0 && h("section", { key: "progress", class: "progress" },
        h("p", {}, `${done.length} of ${all} upgraded`), h("div", { class: "bar" }, h("i", { style: { width: `${(100 * done.length) / all}%` } })),
        ms?.items?.length > 0 && h("div", { id: "milestones" },
          ms.items.map((each) => h("p", { key: each.key }, h("strong", {}, `${each.label} by ${day(each.deadline)}`),
            h("span", { class: { "At risk": "you-text", Overdue: "bad-text" }[each.status] || "" }, `${each.upgraded} of ${each.total} upgraded. ${each.status}.`))),
          h("p", {}, ms.notice)))));
}

// One file

const chips = (item) => item.algorithms.length > 0 && h("p", { class: "swap" },
  item.algorithms.map((name) => h("span", { class: "from" }, name)),
  !item.upgraded && item.becomes.length > 0 && [icons.arrow(), item.becomes.map((name) => h("span", { class: "to" }, name))]);

function head(item) {
  return [h("h1", {}, item.data), h("p", { class: "path" }, item.path, item.owner && item.owner !== "Unassigned" && h("span", {}, `Owner: ${item.owner}`))];
}

function background(item) {
  const urgent = item.band === "Plan" ? "How urgent this is" : "Why this is urgent";
  const out = [];
  if (item.step && item.draftable && !item.upgraded) out.push(fold("step", "What has to change", h("p", {}, rich(item.step))));
  if (item.parts.length && !item.upgraded) {
    out.push(fold("score", `${urgent}: ${item.score} of 100`, h("ul", { class: "score" }, item.parts.map((part) =>
      h("li", {}, h("span", {}, part.reason), h("small", {}, `${part.label}, ${part.points} of ${part.out_of}`))))));
  }
  if (item.findings.length) {
    out.push(fold("found", item.upgraded ? "Still used to read old records" : `Where the old crypto is: ${count(item.findings.length, "place")}`,
      h("ul", { class: "found" }, item.findings.map((f) => h("li", {},
        h("small", {}, f.file === item.path ? `Line ${f.line}` : `${f.file}, line ${f.line}`), f.snippet && h("code", {}, f.snippet), h("p", {}, f.message))))));
  }
  return out;
}

function draftButton(item, label) {
  if (!state.can_draft) {
    if (!state.ai?.providers?.length) return h("p", { class: "soft" }, state.ai?.message || "AI is turned off, so pqshift can't draft this.");
    return h("div", { class: "go" }, h("button", { type: "button", class: "pri", popovertarget: "ai-pop" }, signingIn(state) ? "Finish signing in" : "Sign in to AI to draft the fix"));
  }
  const on = ui.tests[item.path] ?? Boolean(state.run_tests);
  return h("div", { class: "go" },
    h("button", { type: "button", class: "pri", disabled: ui.sending === "draft", onclick: () => attempt("draft", async () => {
      state.jobs[item.path] = await call("/api/draft", { path: item.path, run_tests: Boolean(item.tests) && on });
    }) }, label),
    item.tests && h("label", { class: "tick" },
      h("input", { type: "checkbox", checked: on, onchange: (event) => { ui.tests[item.path] = event.target.checked; render(); } }),
      h("span", {}, "Run the project's tests too", h("small", {}, h("code", {}, item.tests),
        !state.run_tests && h("span", {}, " This runs the project's code on your computer, so only tick it if you trust the project.")))));
}

const isTime = (part) => part.label === "Time";

function beforeScreen(item) {
  const last = item.draft;
  const job = state.jobs[item.path];
  return [
    ...head(item), chips(item),
    item.review_note && h("p", { class: "box you" }, rich(item.review_note)),
    job?.error && h("div", { class: "box bad", role: "alert" }, h("strong", {}, "AI stopped before it finished"), h("p", { class: "output" }, job.error)),
    last?.status === "rejected" && h("p", { class: "box" }, h("strong", {}, `${last.reviewer} rejected the last draft. `), last.reason),
    item.draftable
      ? [item.parts.filter(isTime).map((part) => h("p", { class: "lead" }, part.reason)), draftButton(item, last || job?.error ? "Draft it again" : "Draft the fix with AI"),
        h("p", { class: "soft" }, "AI writes the new version and pqshift checks it on a copy. Your code stays as it is until you approve.")]
      : h("div", { class: "box you" }, h("strong", {}, "This one needs a person"), h("p", {}, rich(item.step))),
    h("div", { class: "folds" }, job?.error && job.steps?.length > 0 && fold("trail", "What AI did before it stopped", timeline(job.steps.filter((step) => step.state !== "wait"))), background(item)),
  ];
}

function workingScreen(item) {
  const steps = [...(state.jobs[item.path].steps || []), { key: "review", attempt: 0, state: "wait", seconds: 0 }];
  return [...head(item), nowBar(steps), timeline(steps), h("p", { class: "soft" }, "You can open another file while this runs.")];
}

function diffView(text) {
  return h("pre", { class: "code diff", tabindex: "0", "aria-label": "Changes, line by line" }, text.split("\n").slice(2).map((line) =>
    h("div", { class: /^(@@|--- |\+\+\+ )/.test(line) ? "mark" : line[0] === "+" ? "add" : line[0] === "-" ? "cut" : "" }, line || " ")));
}

function checksFold(draft) {
  const skipped = draft.checks.filter((check) => check.passed === null).length;
  const passed = draft.checks.filter((check) => check.passed).length;
  const failed = draft.checks.length - passed - skipped;
  const title = failed ? `${count(passed, "check")} passed, ${failed} failed` : skipped ? `${count(passed, "check")} passed, ${skipped} not run` : `All ${passed} checks passed`;
  return fold("checks", title, h("ul", { class: "checks" }, draft.checks.map((check) => h("li", {},
    icons[check.passed ? "ok" : check.passed === null ? "skip" : "bad"](), h("span", {}, check.passed === null ? check.name.replace(/ pass$/, "") : check.name, h("small", { class: check.passed === false ? "output" : "" }, check.detail))))));
}

function historyFold(draft) {
  const steps = draft.steps || [];
  const time = steps.length ? `, ${clock(total(steps))}` : "";
  return fold("history", `How AI got here: ${count(draft.attempts, "attempt")}${time}`, h("p", {}, `Written by ${draft.written_by}.`), steps.length > 0 && timeline(steps));
}

const todoFold = (draft, open) => draft.before_release.length > 0
  && h("details", { key: "release", open }, h("summary", {}, `Before you release: ${count(draft.before_release.length, "thing")} to do`), lines(draft.before_release));

function reviewScreen(item, draft) {
  const untested = draft.checks.filter((check) => check.passed === null);
  return [
    ...head(item), chips(item), h("p", { class: "lead" }, rich(draft.summary)),
    untested.map((check) => h("p", { class: "box you" }, h("strong", {}, "The project's tests have not run on this code. "), check.detail.replace(/^Not run\. /, ""))),
    draft.look_closely_at.length > 0 && [h("h2", {}, "Look at these yourself"), h("ul", { class: "look" }, draft.look_closely_at.map((line) =>
      h("li", {}, h("label", {}, h("input", { type: "checkbox" }), h("span", {}, rich(line))))))],
    h("h2", {}, "What changed"),
    draft.also.length > 0 && h("p", { class: "soft" }, `It also changes ${draft.also.join(" and ")}.`),
    diffView(draft.diff),
    h("div", { class: "folds" }, checksFold(draft), todoFold(draft), historyFold(draft), background(item)),
  ];
}

function decisionBar(item, draft) {
  const steps = state.approving[item.path];
  if (steps || ui.sending === "approve") {
    const checks = steps?.find((step) => step.checks)?.checks || [];
    const live = checks.findIndex((check) => check.state === "live");
    const saving = steps?.some((step) => step.key === "apply" && step.state === "live");
    return h("div", { key: "wait", class: "decide busy", role: "status" }, icons.live(),
      h("span", {}, saving ? "Saving it to your code" : live >= 0 ? `Checking it once more, ${live + 1} of ${checks.length}: ${checks[live].name}` : "Checking it once more before it changes your code"));
  }
  const rejecting = ui.rejecting === draft.id;
  const send = (kind, more) => attempt(kind, () => call(`/api/${kind}`, { draft: draft.id, reviewer: ui.name, ...more }));
  return h("form", { key: `decide-${draft.id}`, class: "decide", onsubmit: async (event) => {
    event.preventDefault();
    const reason = event.target.elements.reason?.value;
    if (rejecting ? await send("reject", { reason }) : await send("approve", { sha256: draft.after_sha256 })) ui.rejecting = "";
    render();
  } },
  h("label", { key: "name" }, h("span", {}, "Your name"), h("input", { name: "reviewer", autocomplete: "name", required: true, value: ui.name, oninput: (event) => { ui.name = event.target.value; } })),
  rejecting && h("label", { key: "reason", class: "grow" }, h("span", {}, "What should the next draft do better?"), h("input", { name: "reason", required: true, autocomplete: "off" })),
  h("button", { key: "yes", type: "submit", class: "pri", disabled: Boolean(ui.sending) }, rejecting ? "Reject this draft" : "Approve and apply"),
  h("button", { key: "no", type: "button", class: "sec", disabled: Boolean(ui.sending), onclick: () => {
    ui.rejecting = rejecting ? "" : draft.id;
    render();
    if (!rejecting) document.querySelector(ui.name ? ".decide [name=reason]" : ".decide [name=reviewer]")?.focus();
  } }, rejecting ? "Cancel" : "Reject"));
}

function failedScreen(item, draft) {
  const failed = draft.checks.find((check) => check.passed === false);
  return [
    ...head(item), chips(item),
    h("div", { class: "box bad" }, h("strong", {}, `The draft failed a check after ${count(draft.attempts, "attempt")}`),
      failed && [h("p", {}, failed.name), h("p", { class: "output" }, failed.detail)], h("p", {}, "It can't be approved, and your code has not changed.")),
    draftButton(item, "Draft it again"),
    h("div", { class: "folds" }, historyFold(draft), checksFold(draft), fold("diff", "What AI tried", h("p", {}, rich(draft.summary)), diffView(draft.diff)), background(item)),
  ];
}

function upgradedScreen(item, draft) {
  return [
    ...head(item),
    h("div", { class: "box ok" }, h("strong", {}, "Upgraded"),
      h("p", {}, item.findings.length
        ? `New data uses the approved algorithms. Records saved earlier still depend on ${item.algorithms.join(" and ")} until you re-encrypt or re-sign them.`
        : "New data uses the approved algorithms, and no RSA or ECC is left in this file."),
      draft?.reviewer && h("p", {}, `${draft.reviewer} approved it on ${when(draft.decided)}.`)),
    h("div", { class: "folds" }, draft && [todoFold(draft, true), fold("diff", "What changed", h("p", {}, rich(draft.summary)), diffView(draft.diff)), checksFold(draft), historyFold(draft)], background(item)),
  ];
}

function filePane(item) {
  if (!item) return h("main", { key: "none" }, h("div", { class: "pad" }, h("h1", {}, "There is nothing to fix here"), h("p", { class: "lead" }, state.headline)));
  const draft = liveDraft(item);
  const job = state.jobs[item.path];
  let screen = "before";
  if (job?.running) screen = "working";
  else if (item.upgraded) screen = "upgraded";
  else if (draft && !job?.error) screen = draft.status === "failed" ? "failed" : "review";
  const body = {
    before: () => beforeScreen(item), working: () => workingScreen(item), upgraded: () => upgradedScreen(item, draft),
    failed: () => failedScreen(item, draft), review: () => reviewScreen(item, draft),
  }[screen]();
  return h("main", { key: `${item.path} ${screen} ${draft?.id || ""}` }, h("div", { class: "pad" }, body), screen === "review" && decisionBar(item, draft));
}

// Decision log and the rest

const back = () => h("button", { type: "button", class: "link back", onclick: () => show("file") }, "Back to the files");

function logPane() {
  const signed = { valid: ["Signed", "ok-text"], invalid: ["Invalid signature", "bad-text"], unsigned: ["Not signed", "soft"] };
  const cells = (e) => {
    const [label, cls] = signed[e.signature_status] || signed.unsigned;
    return h("tr", {}, h("td", {}, when(e.time)), h("td", {}, e.event), h("td", {}, h("code", {}, e.path)), h("td", {}, e.by),
      h("td", {}, e.model || ""), h("td", { class: cls }, label), h("td", {}, e.reason || ""));
  };
  return h("main", { key: "log" }, h("div", { class: "pad" }, back(), h("h1", {}, "Decision log"),
    state.log_intact === false && h("p", { class: "box bad", role: "alert" }, "Someone has edited this log. Don't rely on it."),
    state.log.length ? h("div", { class: "scroll", tabindex: "0", role: "region", "aria-label": "Decision log" }, h("table", {},
      h("thead", {}, h("tr", {}, ["When", "What", "File", "Who", "AI model", "Signature", "Reason"].map((name) => h("th", { scope: "col" }, name)))),
      h("tbody", {}, state.log.map(cells)))) : h("p", { class: "lead" }, "Nothing has been decided yet.")));
}

function otherPane() {
  return h("main", { key: "other" }, h("div", { class: "pad" }, back(), h("h1", {}, "Other things the scan saw"),
    h("p", { class: "lead" }, "None of these are work for you right now."),
    state.aside.filter((group) => group.rows.length).map((group) => h("section", { key: group.title }, h("h2", {}, group.title),
      h("ul", { class: "found" }, group.rows.map((each) => h("li", {}, h("p", {}, each.text),
        h("small", {}, each.files.slice(0, 4).join(", "), each.count > 4 && ` and ${each.count - 4} more`))))))));
}

function render() {
  if (!state) {
    draw(byId("notice"), ui.notice);
    byId("notice").hidden = !ui.notice;
    return;
  }
  drawTop();
  const everyone = groups();
  if (!state.items.some((item) => item.path === ui.selected)) {
    ui.selected = [...everyone.you, ...everyone.working, ...everyone.todo, ...everyone.done][0]?.path ?? null;
  }
  const item = state.items.find((each) => each.path === ui.selected);
  const note = state.note && state.note !== state.ai?.message ? state.note : "";
  byId("notice").hidden = !ui.notice;
  draw(byId("notice"), ui.notice && [h("span", {}, ui.notice), h("button", { type: "button", class: "link", onclick: () => { ui.notice = ""; render(); } }, "Close")]);
  draw(byId("app"), state.opening.running ? openingScreen() : !state.project ? startScreen()
    : h("div", { key: "body", class: "body" }, sidebar(), h("div", { class: "pane" }, note && ui.view === "file" && h("p", { class: "note" }, note),
      ui.view === "log" ? logPane() : ui.view === "other" ? otherPane() : filePane(item))));
  document.title = state.opening.running ? "Opening | pqshift" : state.project ? `${state.project} | pqshift` : "pqshift";
}

document.addEventListener("visibilitychange", () => { if (!document.hidden) refresh(); });
refresh();
