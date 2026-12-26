// The changes, file by file, with line numbers.
import { h } from "./dom.js";
import { fold } from "./fold.js";
import { text } from "./text.js";

const seen = new Map(); // a long diff is read once, not on every update

/** Read a unified diff. The line counts of each part decide what a line is, so "--- x" in the code stays code. */
export function readDiff(raw) {
  const files = [];
  let file = null, before = 0, after = 0, old = 0, now = 0;
  const lines = raw.split("\n");
  for (let at = 0; at < lines.length; at += 1) {
    const line = lines[at];
    if (before <= 0 && after <= 0) {
      const part = /^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@/.exec(line);
      if (part && file) {
        [old, now] = [Number(part[1]), Number(part[3])];
        [before, after] = [Number(part[2] ?? 1), Number(part[4] ?? 1)];
        if (file.lines.length) file.lines.push({ kind: "gap", text: text.details.line(now) });
      } else if (line.startsWith("--- ") && lines[at + 1]?.startsWith("+++ ")) {
        file = { name: lines[at + 1].slice(4).replace(/^draft\//, ""), added: 0, removed: 0, lines: [] };
        files.push(file);
        at += 1;
      }
      continue;
    }
    const kind = line[0] === "+" ? "add" : line[0] === "-" ? "cut" : "same";
    if (kind !== "add") before -= 1;
    if (kind !== "cut") after -= 1;
    if (kind === "add") file.added += 1;
    if (kind === "cut") file.removed += 1;
    file.lines.push({ kind, number: kind === "cut" ? old : now, text: line.slice(1) });
    if (kind !== "add") old += 1;
    if (kind !== "cut") now += 1;
  }
  return files;
}

function read(draft) {
  if (!seen.has(draft.id)) {
    seen.set(draft.id, readDiff(draft.diff).map((file) => ({ ...file, view: h("div", { class: "diff" }, file.lines.map((line) =>
      h("div", { class: line.kind }, line.kind === "gap" ? line.text : [h("i", {}, line.number), h("b", {}, { add: "+", cut: "-" }[line.kind] || " "), h("span", {}, line.text)]))) })));
  }
  return seen.get(draft.id);
}

export function diffSize(draft) {
  const files = read(draft);
  const [added, removed] = ["added", "removed"].map((key) => files.reduce((sum, file) => sum + file[key], 0));
  return h("p", { class: "size" }, h("span", { class: "ok-text" }, text.code.added(added)), h("span", { class: "bad-text" }, text.code.removed(removed)));
}

export const diffFiles = (draft) => read(draft).map((file) => fold(`${draft.id} diff ${file.name}`, { title: file.name.split("/").at(-1), open: true, cls: "file" }, () => file.view));
