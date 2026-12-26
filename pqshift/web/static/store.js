// What the page knows, how it asks the server, and what the person can do.

export const page = document.body.dataset;
const BLANK = { project: null, ai: null, ai_setup: {}, ai_login: {}, ai_triage: {}, items: [], log: [], jobs: {}, approving: {}, aside: [], opening: {}, milestones: null };

// Small things worth keeping between visits. The page works the same without them.
export const kept = {
  get(name, otherwise) {
    try { return JSON.parse(localStorage.getItem(`pqshift.${name}`)) ?? otherwise; } catch { return otherwise; }
  },
  set(name, value) {
    try { localStorage.setItem(`pqshift.${name}`, JSON.stringify(value)); } catch { /* private window */ }
  },
};

export const store = { state: null, render() {} };

export const ui = {
  selected: decodeURIComponent(location.hash.slice(1)) || null,
  view: "file", // or "log", "other"
  open: new Map(), // which sections the person opened or closed
  drawer: false, // the list, on a small screen
  side: kept.get("side", true),
  diff: kept.get("diff", false),
  sheet: false, // the changes, on a small screen
  name: kept.get("name", ""),
  ticks: kept.get("ticks", {}), // what someone already looked at, per draft
  aside: kept.get("aside", {}), // files put away, per project
  asking: {}, // what to change, per draft, while it is typed
  tests: {}, notice: "", undo: null, sending: "", copied: "", seenNote: "",
};

let timer = null;
let misses = 0;

export async function call(path, body) {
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

export const signingIn = (now) => Boolean(now.ai_login?.running || now.ai_setup?.running);
const isBusy = (now) => now.opening.running || signingIn(now) || now.ai_triage?.running
  || Object.values(now.jobs).some((job) => job.running) || Object.keys(now.approving || {}).length > 0;

export async function refresh() {
  try {
    store.state = { ...BLANK, ...(await call("/api/state")) };
    ui.notice = ui.notice.startsWith("Can't reach") ? "" : ui.notice;
    remember();
  } catch (error) {
    ui.notice = error.message;
  }
  store.render();
  follow();
}

// While something runs, ask how far it is. When something ends, load everything again.
function follow() {
  const { state } = store;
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
      store.render();
      follow();
      return;
    }
    timer = null;
    const before = store.state;
    const ended = (before.opening.running && !now.opening.running)
      || (signingIn(before) && !signingIn(now))
      || (before.ai_triage?.running && !now.ai_triage?.running)
      || Object.keys(before.jobs).some((path) => before.jobs[path].running && !now.jobs[path]?.running)
      || Object.keys(before.approving).some((path) => !now.approving[path]);
    const failed = before.opening.running && now.opening.error;
    Object.assign(before, now);
    if (failed && before.project) ui.notice = now.opening.error;
    if (ended) return refresh();
    store.render();
    follow();
  }, 800);
}

/** Do something the person asked for, and say so if it fails. */
export async function attempt(kind, work) {
  Object.assign(ui, { notice: "", undo: null, sending: kind });
  store.render();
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

export const ai = {
  choose: (provider) => attempt("ai", () => call("/api/ai/choose", { provider })),
  login: (provider, noBrowser) => attempt("login", () => call("/api/ai/login", { provider, no_browser: noBrowser, auto_install: true })),
  submitCode: (code, loginId) => attempt("code", () => call("/api/ai/login/code", { code, login_id: loginId || "" })),
  cancel: () => attempt("cancel", () => call("/api/ai/login/cancel", { login_id: store.state.ai_login?.login_id || "" })),
  async copy(text) {
    try {
      await navigator.clipboard.writeText(text);
      Object.assign(ui, { copied: text, notice: "" });
    } catch {
      ui.notice = "Your browser didn't allow copying. Right-click the sign-in button and copy its link instead.";
    }
    store.render();
  },
};

// Projects

export const closePopovers = () => document.querySelectorAll("[popover]:popover-open").forEach((box) => box.hidePopover());

export function openProject(target) {
  closePopovers();
  Object.assign(ui, { selected: null, view: "file", drawer: false, sheet: false });
  history.replaceState(null, "", location.pathname);
  attempt("open", () => call("/api/open", { target }));
}

export const recents = () => kept.get("recents", []);
export const forget = (target) => { kept.set("recents", recents().filter((each) => each.target !== target)); store.render(); };
function remember() {
  const { project, opening } = store.state;
  if (!project || opening.running || opening.error || !opening.target) return;
  kept.set("recents", [{ target: opening.target, name: project, time: Date.now() }, ...recents().filter((each) => each.target !== opening.target)].slice(0, 4));
}

// Files

export const liveDraft = (item) => {
  const draft = item.draft;
  return draft && draft.status !== "rejected" && !(draft.status === "approved" && !item.upgraded) ? draft : null;
};

const putAway = () => ui.aside[store.state.project] || [];
export const isAside = (item) => putAway().includes(item.path);

/** Where a file is: working, you (someone has to act), done, aside, or how soon to fix it. */
function place(item) {
  const { state } = store;
  if (state.jobs[item.path]?.running || state.approving[item.path]) return "working";
  if (item.upgraded) return "done";
  if (isAside(item)) return "aside";
  if (state.jobs[item.path]?.error || liveDraft(item)) return "you";
  return { "Fix now": "now", "Fix next": "next" }[item.band] || "later";
}

export function groups() {
  const found = { you: [], working: [], now: [], next: [], later: [], done: [], aside: [] };
  for (const item of store.state.items) found[place(item)].push(item);
  return found;
}

/** What to look at first: whatever waits for the person, then the most urgent. */
export function upNext(except) {
  const { you, now, next, later } = groups();
  return [...you, ...now, ...next, ...later].find((item) => item.path !== except);
}

export function pick(path) {
  Object.assign(ui, { selected: path, view: "file", drawer: false, sheet: false, notice: "", undo: null });
  history.replaceState(null, "", path ? `#${encodeURIComponent(path)}` : location.pathname);
  store.render();
}

export function setAside(item, away) {
  const { project } = store.state;
  const next = upNext(item.path);
  ui.aside = { ...ui.aside, [project]: putAway().filter((path) => path !== item.path).concat(away ? item.path : []) };
  kept.set("aside", ui.aside);
  if (!away) return pick(item.path);
  pick(next?.path || item.path);
  Object.assign(ui, { notice: `${fileName(item)} is set aside. It still counts as not upgraded.`, undo: () => setAside(item, false) });
  const { undo } = ui;
  setTimeout(() => { if (ui.undo === undo) { Object.assign(ui, { notice: "", undo: null }); store.render(); } }, 8000);
  store.render();
}

/** The file name, with its folder only when another file has the same name. */
const base = (path) => path.split("/").at(-1);
export const fileName = (item) => base(item.path);
export function folderHint(item) {
  const twins = store.state.items.filter((each) => each !== item && base(each.path) === base(item.path));
  if (!twins.length) return "";
  const parts = item.path.split("/").slice(0, -1);
  return parts.find((part, at) => twins.every((twin) => twin.path.split("/")[at] !== part)) || parts.at(-1) || "";
}
export const about = (item) => (item.data === "Not described yet" ? "" : item.data);

// Sections that open and close

export const isOpen = (key, otherwise) => ui.open.get(key) ?? otherwise;
export const flip = (key, to) => { ui.open.set(key, to); store.render(); };
