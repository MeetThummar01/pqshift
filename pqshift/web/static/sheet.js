// The code or the details of one file, over everything else. Nobody has to open these to make a decision.
import { button } from "./card.js";
import { diffFiles, diffSize } from "./diff.js";
import { h, icons, rich } from "./dom.js";
import { fold } from "./fold.js";
import { byPath, fileName, later, liveDraft, place, store, ui } from "./store.js";
import { checkList, timeline } from "./steps.js";
import { ago, text } from "./text.js";
import { advice } from "./work.js";

const words = text.details;
export const closeSheet = () => { ui.sheet = null; store.render(); };
const state = (check) => (check.passed ? "ok" : check.passed === null ? "skip" : "bad");

function details(item) {
  const draft = liveDraft(item);
  const facts = item.facts;
  const job = store.state.jobs[item.path];
  const steps = draft?.steps?.length ? draft.steps : job?.error ? (job.steps || []).filter((step) => step.state !== "wait") : [];
  const lines = (list) => h("ul", { class: "spaced" }, list.map((each) => h("li", {}, rich(each))));
  const key = (name) => `${item.path} ${draft?.id || ""} ${name}`;
  return [
    item.path !== fileName(item) && h("p", {}, h("code", {}, item.path)),
    item.owner && item.owner !== "Unassigned" && h("p", { class: "soft" }, `${words.owner}: ${item.owner}`),
    item.upgraded && item.findings.length > 0 && h("p", {}, words.oldRecords(item.algorithms)),
    item.upgraded && draft?.reviewer && h("p", {}, words.approved(draft.reviewer, ago(draft.decided))),
    h("div", { class: "folds" },
      draft && fold(key("notes"), { title: words.notes }, () => [h("p", {}, rich(draft.summary)), h("p", {}, words.by(draft.written_by))]),
      draft && fold(key("checks"), { title: words.checks, side: draft.checks.length, open: draft.status === "failed" }, () => checkList(draft.checks.map((check) => ({ ...check, state: state(check) })))),
      draft?.before_release.length > 0 && fold(key("tasks"), { title: words.tasks, side: draft.before_release.length }, () => lines(draft.before_release)),
      (draft || steps.length > 0) && fold(key("history"), { title: words.history }, () => (steps.length ? timeline(steps, key("step")) : h("p", {}, words.noHistory))),
      !draft && item.step && fold(key("what"), { title: words.what }, () => h("p", {}, rich(advice(item)))),
      !item.upgraded && facts && fold(key("why"), { title: words.why }, () => [
        facts.described ? h("p", {}, `${text.ai.data(item.data)}. ${words.sensitivity[facts.sensitivity]}`) : h("p", {}, words.unknown),
        h("p", {}, words.until(facts.until, facts.signs_only)), h("p", {}, words.quantum(facts.quantum_year)), h("p", {}, words.exposure[facts.exposure]), h("p", {}, words.points(item.score))]),
      item.findings.length > 0 && fold(key("where"), { title: words.where, side: item.findings.length }, () => h("ul", { class: "spaced" }, item.findings.map((f) =>
        h("li", {}, h("small", {}, `${f.file === item.path ? words.line(f.line) : words.inFile(f.file, f.line)}: ${f.algorithm}`), f.snippet && h("code", {}, f.snippet)))))),
    place(item) === "later" && button(words.back, () => later(item, false), "sec"),
  ];
}

export function sheet() {
  const item = ui.sheet && byPath(ui.sheet.path);
  if (!item) return null;
  const draft = liveDraft(item);
  const code = ui.sheet.kind === "code" && draft;
  return h("div", { key: `sheet ${ui.sheet.kind} ${item.path}`, class: code ? "sheet wide" : "sheet", role: "dialog", "aria-modal": "true", "aria-label": code ? text.code.title : fileName(item) },
    h("header", {}, h("h2", {}, fileName(item)), h("button", { type: "button", class: "sec close", onclick: closeSheet }, icons.close(), text.links.close)),
    h("div", { class: "sheet-body" }, code ? [diffSize(draft), diffFiles(draft)] : details(item)));
}
