// One file, told as a short thread: what happened, what it needs from you, and one box to answer in.
import { diffPanel, diffSize } from "./diff.js";
import { h, icons, rich } from "./dom.js";
import { fold } from "./fold.js";
import { about, attempt, call, fileName, flip, folderHint, isAside, isOpen, kept, liveDraft, pick, setAside, signingIn, store, ui, upNext } from "./store.js";
import { stepName, timeline, total } from "./steps.js";
import { ago, count, took } from "./words.js";

const lines = (list) => h("ul", { class: "plain-list" }, list.map((line) => h("li", {}, rich(line))));

/** Which screen a file is on. */
function stage(item) {
  const job = store.state.jobs[item.path];
  const draft = liveDraft(item);
  if (job?.running) return "working";
  if (item.upgraded) return "upgraded";
  if (draft && !job?.error) return draft.status === "failed" ? "failed" : "review";
  return "before";
}

// The changes sit beside the thread on a wide screen and over it on a small one.

const wide = matchMedia("(min-width: 1180px)");
const changesShown = () => (wide.matches ? ui.diff : ui.sheet);
function showChanges(on) {
  if (wide.matches) kept.set("diff", ui.diff = on);
  else ui.sheet = on;
  store.render();
}
wide.addEventListener("change", () => store.state && store.render());

const shownDraft = (item) => (["review", "failed", "upgraded"].includes(stage(item)) ? liveDraft(item) : null);
const changesRow = (draft) => h("section", { key: "changes", class: "fold" },
  h("button", { type: "button", class: "fold-head", "aria-pressed": String(changesShown()), onclick: () => showChanges(!changesShown()) },
    icons.diff(), h("span", { class: "fold-title" }, draft.also.length ? `Changes in ${draft.also.length + 1} files` : "Changes"),
    h("span", { class: "fold-side" }, diffSize(draft)), changesShown() ? icons.close() : icons.right()));

// Lines that open

function checksFold(draft) {
  const at = (value) => draft.checks.filter((check) => check.passed === value).length;
  const side = [h("span", {}, `${at(true)} passed`), at(false) > 0 && h("span", { class: "bad-text" }, `${at(false)} failed`),
    at(null) > 0 && h("span", { class: "you-text" }, "tests not run")];
  return fold(`${draft.id} checks`, { title: "Checks", side, icon: at(false) ? icons.bad() : at(null) ? icons.skip() : icons.ok() }, () =>
    h("ul", { class: "checks" }, draft.checks.map((check) => h("li", {}, icons[check.passed ? "ok" : check.passed === null ? "skip" : "bad"](),
      h("span", {}, check.passed === null ? check.name.replace(/ pass$/, "") : check.name, h("small", { class: check.passed === false ? "output" : "" }, check.detail))))));
}

const releaseFold = (draft, open) => draft.before_release.length > 0
  && fold(`${draft.id} release`, { title: "Before you release", side: count(draft.before_release.length, "thing"), icon: icons.up(), open }, () => lines(draft.before_release));

function workedFold(draft) {
  const steps = draft.steps || [];
  const tries = draft.attempts > 1 ? `, ${draft.attempts} attempts` : "";
  const title = steps.length ? `AI worked for ${took(total(steps))}${tries}` : `AI drafted this${tries}`;
  return fold(`${draft.id} worked`, { title, cls: "worked" }, () => [
    steps.length > 0 ? timeline(steps, draft.id) : h("p", {}, "This draft was made before pqshift kept the steps."),
    h("p", { class: "small" }, `Written by ${draft.written_by}, ${ago(draft.created)}.`)]);
}

/** The points to look at, one open at a time. Ticking one opens the next. */
function lookFold(draft) {
  const points = draft.look_closely_at;
  if (!points.length) return null;
  const ticked = ui.ticks[draft.id] || [];
  const next = points.findIndex((_, at) => !ticked.includes(at));
  const current = ui.open.get(`${draft.id} point`) ?? next;
  const tick = (at, on) => {
    ui.ticks = { ...ui.ticks, [draft.id]: ticked.filter((each) => each !== at).concat(on ? at : []) };
    kept.set("ticks", ui.ticks);
    ui.open.delete(`${draft.id} point`);
    store.render();
  };
  return fold(`${draft.id} look`, { title: "Look at these yourself", side: ticked.length === points.length ? "all done" : `${ticked.length} of ${points.length}`,
    icon: ticked.length === points.length ? icons.ok() : h("i", { class: "dot you" }), open: true }, () =>
    h("ul", { class: "look" }, points.map((point, at) => h("li", { class: `${at === current ? "now" : ""}${ticked.includes(at) ? " ticked" : ""}` },
      h("input", { type: "checkbox", "aria-label": `I looked at point ${at + 1}`, checked: ticked.includes(at), onchange: (event) => tick(at, event.target.checked) }),
      h("button", { type: "button", "aria-expanded": String(at === current), onclick: () => { ui.open.set(`${draft.id} point`, at === current ? -1 : at); store.render(); } }, rich(point))))));
}

function aboutFold(item, open = false) {
  const places = item.findings.length;
  return fold(`${item.path} about`, { title: "About this file", side: !item.upgraded && item.parts.length ? `urgency ${item.score} of 100` : "", icon: icons.wait(), open }, () => [
    h("p", {}, h("code", {}, item.path)),
    item.owner && item.owner !== "Unassigned" && h("p", {}, `Owner: ${item.owner}`),
    !item.upgraded && item.parts.length > 0 && [h("h3", {}, "How urgent it is"), h("ul", { class: "score" }, item.parts.map((part) =>
      h("li", {}, h("span", {}, part.reason), h("small", {}, `${part.points} of ${part.out_of}`))))],
    places > 0 && [h("h3", {}, item.upgraded ? "Still used to read old records" : `Old crypto in ${count(places, "place")}`), h("ul", { class: "found" }, item.findings.map((f) => h("li", {},
      h("small", {}, f.file === item.path ? `Line ${f.line}` : `${f.file}, line ${f.line}`), f.snippet && h("code", {}, f.snippet), h("p", {}, f.message))))],
  ]);
}

/** What has to change, without the note that is shown on its own. */
const step = (item) => (item.review_note ? item.step.replace(`${item.review_note}. `, "") : item.step);

/** What AI says it did. A long answer shows its start. */
function said(draft) {
  const key = `${draft.id} said`;
  const all = draft.summary.length < 260 || isOpen(key, false);
  return h("div", { class: "said" }, h("p", { class: all ? "lead" : "lead start" }, rich(draft.summary)),
    !all && h("button", { type: "button", class: "link", onclick: () => flip(key, true) }, "Read the rest"));
}

const swap = (item) => item.algorithms.length > 0 && !item.upgraded && h("p", { class: "swap" }, item.algorithms.join(", "),
  item.becomes.length > 0 && [icons.right(), h("strong", {}, item.becomes.join(", "))]);
const told = (tone, title, ...rest) => h("div", { class: `told ${tone}`, role: tone === "bad" ? "alert" : null }, h("p", { class: "lead" }, title), rest);

// Screens. Each one is a few sentences and a few closed lines.

function talk(item) {
  const { state } = store;
  const at = stage(item);
  const job = state.jobs[item.path];
  const draft = liveDraft(item);
  if (at === "working") return timeline([...(job.steps || []), { key: "review", attempt: 0, state: "wait", seconds: 0 }], `${item.path} job`);
  if (at === "review") {
    return [swap(item), workedFold(draft), said(draft),
      h("div", { class: "folds" }, changesRow(draft), lookFold(draft), checksFold(draft), releaseFold(draft), aboutFold(item))];
  }
  if (at === "failed") {
    const failed = draft.checks.find((check) => check.passed === false);
    return [swap(item), workedFold(draft), told("bad", `The draft failed a check after ${count(draft.attempts, "attempt")}. Your code has not changed.`,
      failed && h("p", { class: "output" }, `${failed.name}: ${failed.detail}`)),
    h("div", { class: "folds" }, changesRow(draft), checksFold(draft), aboutFold(item))];
  }
  if (at === "upgraded") {
    return [draft && workedFold(draft), told("ok", "This file is upgraded.", h("p", {}, item.findings.length
      ? `New data uses the approved algorithms. Records saved earlier still depend on ${item.algorithms.join(" and ")} until you re-encrypt or re-sign them.`
      : "New data uses the approved algorithms, and no RSA or ECC is left in it."),
    draft?.reviewer && h("p", {}, `${draft.reviewer} approved it ${ago(draft.decided)}.`)),
    h("div", { class: "folds" }, draft && [releaseFold(draft, true), changesRow(draft), checksFold(draft)], aboutFold(item))];
  }
  const last = item.draft;
  const time = item.parts.find((part) => part.label === "Time");
  return [
    swap(item),
    job?.error && told("bad", "AI stopped before it finished.", h("p", { class: "output" }, job.error)),
    last?.status === "rejected" && told("", `${last.reviewer} sent the last draft back.`, h("p", {}, last.reason)),
    item.draftable ? !job?.error && time && h("p", { class: "lead" }, time.reason) : told("", "This one needs a person.", h("p", {}, rich(step(item)))),
    item.review_note && h("p", { class: "you-text" }, rich(`${item.review_note}.`)),
    item.draftable && item.step && h("p", { class: "soft" }, rich(step(item))),
    h("div", { class: "folds" }, job?.error && job.steps?.length > 0 && fold(`${item.path} stopped`, { title: "What AI did before it stopped", icon: icons.wait() },
      () => timeline(job.steps.filter((step) => step.state !== "wait"), `${item.path} stopped`)), aboutFold(item, !item.draftable)),
  ];
}

// The box at the bottom holds the one thing to do next.

const send = async (item, runTests) => {
  store.state.jobs[item.path] = await call("/api/draft", { path: item.path, run_tests: runTests });
};
const testsOn = (item) => Boolean(item.tests) && (ui.tests[item.path] ?? Boolean(store.state.run_tests));

function testsTick(item) {
  return item.tests && h("label", { class: "tick" },
    h("input", { type: "checkbox", checked: testsOn(item), onchange: (event) => { ui.tests[item.path] = event.target.checked; store.render(); } }),
    h("span", {}, "Also run ", h("code", {}, item.tests), !store.state.run_tests && h("small", {}, "This runs the project's own code, so only tick it if you trust it.")));
}

const busyDock = (text, seconds) => h("div", { key: "busy", class: "composer busy", role: "status" }, icons.live(), h("span", {}, text), seconds > 0 && h("time", {}, took(seconds)));

function draftDock(item, label) {
  const { state } = store;
  if (!state.can_draft) {
    if (!state.ai?.providers?.length) return h("div", { class: "composer" }, h("p", {}, state.ai?.message || "AI is turned off, so pqshift can't draft this."));
    return h("div", { key: "signin", class: "composer" }, h("p", {}, "AI writes the fix, so sign in to one first."), h("div", { class: "actions" },
      h("button", { type: "button", class: "pri", popovertarget: "ai-pop" }, signingIn(state) ? "Continue signing in" : "Sign in to AI")));
  }
  return h("div", { key: "draft", class: "composer" }, h("p", {}, "AI works on a copy. Your code changes only when you approve."),
    h("div", { class: "actions" }, testsTick(item),
      h("button", { type: "button", class: "pri", disabled: ui.sending === "draft", onclick: () => attempt("draft", () => send(item, testsOn(item))) }, label)));
}

/** Approve, or say what should be different. Writing something turns the button into "Send it back". */
function reviewDock(item, draft) {
  const steps = store.state.approving[item.path];
  if (steps || ui.sending === "approve") {
    const checks = steps?.find((step) => step.checks)?.checks || [];
    const live = checks.findIndex((check) => check.state === "live");
    const saving = steps?.some((step) => step.key === "apply" && step.state === "live");
    return busyDock(saving ? "Saving it to your code" : live >= 0 ? `Checking it once more, ${live + 1} of ${checks.length}: ${checks[live].name}` : "Checking it once more before it changes your code");
  }
  const { can_draft: canDraft } = store.state;
  const wish = ui.asking[draft.id] || "";
  const asking = Boolean(wish.trim());
  const decide = (kind, more) => attempt(kind, () => call(`/api/${kind}`, { draft: draft.id, reviewer: ui.name.trim(), ...more }));
  const back = async (again) => {
    if (!(await decide("reject", { reason: wish.trim() }))) return;
    delete ui.asking[draft.id];
    if (again) await attempt("draft", () => send(item, testsOn(item)));
    else store.render();
  };
  return h("form", { key: `decide-${draft.id}`, class: "composer decide", onsubmit: (event) => {
    event.preventDefault();
    kept.set("name", ui.name);
    if (!asking) decide("approve", { sha256: draft.after_sha256 });
    else back(canDraft && event.submitter?.name !== "only");
  } },
  h("textarea", { name: "reason", rows: 1, "aria-label": "What should be different", placeholder: "Approve it, or say what should be different", value: wish,
    oninput: (event) => { ui.asking[draft.id] = event.target.value; store.render(); },
    onkeydown: (event) => { if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) { event.preventDefault(); event.target.form.requestSubmit(event.target.form.querySelector(".pri")); } } }),
  h("div", { class: "actions" },
    h("label", { class: "who" }, h("span", {}, "Your name"), h("input", { name: "reviewer", autocomplete: "name", required: true, value: ui.name, placeholder: "Required", oninput: (event) => { ui.name = event.target.value; } })),
    asking && canDraft && h("button", { key: "only", type: "submit", name: "only", class: "ghost", disabled: Boolean(ui.sending) }, "Only reject"),
    h("button", { key: "go", type: "submit", class: "pri", disabled: Boolean(ui.sending) }, !asking ? "Approve and apply" : canDraft ? "Send it back to AI" : "Reject this draft")));
}

function nextDock(item) {
  const next = upNext(item.path);
  if (!next) return h("div", { key: "end", class: "composer" }, h("p", {}, "Nothing else is waiting. You're done here."));
  return h("div", { key: "next", class: "composer" }, h("div", { class: "actions" }, h("p", {}, "Next: ", h("strong", {}, fileName(next))),
    h("button", { type: "button", class: "pri", onclick: () => pick(next.path) }, liveDraft(next) ? "Review it" : "Open it")));
}

function dock(item) {
  const at = stage(item);
  if (at === "working") {
    const steps = store.state.jobs[item.path].steps || [];
    const live = steps.find((step) => step.state === "live");
    return busyDock(live ? stepName(live) : "Starting", total(steps));
  }
  if (at === "review") return reviewDock(item, liveDraft(item));
  if (at === "upgraded") return nextDock(item);
  if (!item.draftable) return nextDock(item);
  return draftDock(item, at === "failed" || item.draft || store.state.jobs[item.path]?.error ? "Draft it again" : "Draft the fix");
}

export function thread(item, start) {
  if (!item) return [h("main", { key: "none" }, h("header", { class: "bar" }, start), h("div", { class: "scroll" }, h("div", { class: "column" }, h("p", { class: "lead" }, "There is nothing to fix here."), h("p", { class: "soft" }, store.state.headline))))];
  const at = stage(item);
  const draft = shownDraft(item);
  const away = isAside(item);
  return [
    h("main", { key: "thread" },
      h("header", { class: "bar" }, start, h("h1", { title: item.path }, fileName(item), [about(item) || folderHint(item)].filter(Boolean).map((text) => h("small", {}, text))), h("span", { class: "space" }),
        (away || !["working", "upgraded"].includes(at)) && h("button", { key: "aside", type: "button", class: "ghost", title: away ? "Put it back in the list" : "Take it out of the list. You can bring it back.", onclick: () => setAside(item, !away) },
          icons.aside(), h("span", { class: "wide-only" }, away ? "Bring back" : "Set aside"))),
      h("div", { key: `${item.path} ${at} ${draft?.id || ""}`, class: "scroll", "data-follow": at === "working" ? "" : null }, h("div", { class: "column" }, talk(item))),
      h("div", { class: "dock" }, dock(item))),
    draft && changesShown() && diffPanel(draft, () => showChanges(false)),
  ];
}
