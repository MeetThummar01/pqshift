// "Status" and "Settings": everything to look up. Each line is closed until someone opens it.
import { aiInUse, aiPanel } from "./ai.js";
import { h, icons, rich } from "./dom.js";
import { fold } from "./fold.js";
import { show } from "./card.js";
import { fileName, forget, go, groups, liveDraft, openProject, page, place, recents, store, ui } from "./store.js";
import { ago, day, shortName, text } from "./text.js";
import { testsOn } from "./work.js";

const words = text.status;
const base = (path) => String(path).split("/").at(-1);

function openFile(item) {
  const at = place(item);
  if (at === "you") go("you", { you: item.path });
  else if (["done", "later"].includes(at)) show("details", item)();
  else go("ai", { ai: item.path });
}

export function statusScreen() {
  const { state } = store;
  const all = groups();
  const files = state.items.length, done = all.done.length;
  const unsafe = files - done - all.later.length;
  const group = (key) => all[key].length > 0 && fold(`status ${key}`, { title: words[key], side: all[key].length, icon: key === "you" && h("i", { class: "dot" }) }, () =>
    h("ul", { class: "names" }, all[key].map((item) => h("li", { key: item.path }, h("button", { type: "button", title: item.path, onclick: () => openFile(item) }, fileName(item))))));
  const tasks = all.done.flatMap((item) => (liveDraft(item)?.before_release || []).map((task) => ({ item, task })));
  const ms = state.milestones;
  const others = state.aside.filter((each) => each.rows.length);
  return h("main", { key: "status", class: "card look-up" }, h("h1", { tabindex: "-1" }, words.title(done, files)),
    h("div", { class: "meter" }, h("i", { style: { width: `${files ? (100 * done) / files : 0}%` } })),
    state.log_intact === false && h("p", { class: "bad-text", role: "alert" }, words.broken),
    h("div", { class: "folds" }, unsafe > 0 && fold("status open", { title: words.open, side: unsafe }, () => ["you", "working", "now", "next", "rest"].map(group)), group("later"), group("done"),
      tasks.length > 0 && fold("status tasks", { title: words.tasks, side: tasks.length }, () => h("ul", { class: "spaced" }, tasks.map(({ item, task }) => h("li", {}, h("small", {}, fileName(item)), h("p", {}, rich(task)))))),
      fold("status records", { title: words.records }, () => [ms?.items?.length > 0 && fold("status dates", { title: words.dates }, () => h("div", { id: "milestones" },
        ms.items.map((each) => h("p", { key: each.key }, h("strong", {}, words.dateLine(words.labels[each.key] || each.label, day(`${each.deadline}T12:00`))),
          h("span", { class: { "At risk": "you-text", Overdue: "bad-text" }[each.status] || "" }, `${words.dateCount(each.upgraded, each.total)} ${words.dateState[each.status] || each.status}`))), h("p", {}, ms.notice))),
      fold("status log", { title: words.log, side: state.log.length }, () => (state.log.length ? state.log.map(logLine) : h("p", {}, words.noLog))),
      others.length > 0 && fold("status other", { title: words.other }, () => others.map(otherLine)),
      h("a", { class: "fold-head", href: "/plan.md", download: "" }, h("span", { class: "fold-title" }, words.plan))])));
}

function logLine(e, at) {
  const log = text.log;
  const signature = { valid: log.valid, invalid: log.invalid }[e.signature_status] || log.unsigned;
  const facts = [[log.when, new Date(e.time).toLocaleString("en-GB")], [log.file, h("code", {}, e.path)], [log.who, e.by], [log.model, e.model], [log.signature, signature], [log.reason, e.reason]];
  return fold(`log ${store.state.log.length - at}`, { title: `${log[e.event] || e.event}: ${base(e.path)}`, side: e.signature_status === "invalid" ? h("span", { class: "bad-text" }, `${log.signature}: ${log.invalid}`) : ago(e.time) },
    () => h("dl", {}, facts.filter(([, value]) => value).map(([name, value]) => [h("dt", {}, name), h("dd", {}, value)])));
}

function otherLine(group) {
  const [, title, count] = /^(.*?)(?: \((\d+)\))?$/.exec(group.title);
  return fold(`other ${group.title}`, { title, side: count }, () => [
    /^Other security/.test(group.title) && h("p", {}, words.quote),
    h("ul", { class: "spaced" }, group.rows.map((each) => h("li", {}, h("p", {}, rich(each.text)), h("small", {}, each.files.slice(0, 3).map(base).join(", "), each.count > 3 && ` ${words.more(each.count - 3)}`))))]);
}

// A project to open

export function openForm() {
  const start = text.start;
  const known = recents();
  const examples = [page.workspace && [start.workspace, page.workspace], page.sample && [start.sample, page.sample], ["open-bank-oss", "https://github.com/JiRaska/open-bank-oss"]]
    .filter((each) => each && !known.some((one) => one.target === each[1]));
  const line = (name, target, note, end) => h("li", { key: target }, h("button", { type: "button", onclick: () => openProject(target) }, name, note && h("small", {}, note)), end);
  return [
    h("form", { class: "open-form", onsubmit: (event) => { event.preventDefault(); openProject(event.target.elements.target.value.trim()); } },
      h("input", { name: "target", "aria-label": start.field, placeholder: start.field, autocomplete: "off", spellcheck: "false", required: true }), h("button", { type: "submit", class: "pri" }, start.open)),
    known.length > 0 && h("section", { key: "known" }, h("h2", {}, start.before), h("ul", { class: "names" }, known.map((each) => line(shortName(each.name), each.target, start.opened(ago(each.time)),
      h("button", { type: "button", class: "icon", "aria-label": start.remove(each.name), onclick: () => forget(each.target) }, icons.close()))))),
    examples.length > 0 && h("section", { key: "examples" }, h("h2", {}, start.examples), h("ul", { class: "names" }, examples.map(([name, target]) => line(name, target)))),
  ];
}

export function settingsScreen() {
  const { state } = store;
  const own = text.settings;
  return h("main", { key: "settings", class: "card look-up" }, h("h1", { tabindex: "-1" }, text.tabs.settings), h("div", { class: "folds" },
    fold("settings ai", { title: own.ai, side: aiInUse()?.name || own.none, open: !aiInUse() }, aiPanel),
    state.project && fold("settings project", { title: own.project, side: shortName(state.project) }, openForm),
    state.project && fold("settings tests", { title: own.tests, side: testsOn() ? own.on : own.off }, () => [h("p", {}, own.testsBody),
      h("label", { class: "tick" }, h("input", { type: "checkbox", checked: testsOn(), onchange: (event) => { ui.tests = event.target.checked; store.render(); } }), h("span", {}, own.testsOn))])));
}
