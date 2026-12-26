// What pqshift is doing, one line per step. The running step is open, finished ones close themselves.
import { h, icons, rich } from "./dom.js";
import { fold } from "./fold.js";
import { count, took } from "./words.js";

// What each step is called while it waits, runs, is done, or failed.
const NAMES = {
  tests: ["Run your tests on the current code", "Running your tests on the current code", "Ran your tests on the current code", "Your tests already fail on the current code"],
  read: ["Read the file", "Reading the file and what it connects to", "Read the file and what it connects to", "Could not read the file"],
  think: ["Think it through", "Thinking", "Thought it through", "AI could not finish"],
  write: ["Write the new code", "Writing the new code", "Wrote the new code", "AI could not finish the code"],
  check: ["Check the new code", "Checking the new code", "Checked the new code", "The new code failed a check"],
  apply: ["Save it to your code", "Saving it to your code", "Saved it to your code", "Could not save it"],
  review: ["Your review"],
  get: ["Get the project", "Getting the project", "Got the project", "Could not get the project"],
  scan: ["Look for old crypto", "Looking for RSA, ECC and other old crypto", "Looked for RSA, ECC and other old crypto", "The scan did not finish"],
  triage: ["Let AI read the files it found", "AI is reading the files it found", "AI read the files it found", "AI could not read every file"],
  rank: ["Rank them by risk", "Ranking them by risk", "Ranked them by risk", "Could not rank them"],
};
const STATES = ["wait", "live", "ok", "bad"];

export const stepName = (step) => NAMES[step.key]?.[STATES.indexOf(step.state)] || step.key;
export const total = (steps) => steps.reduce((sum, step) => sum + step.seconds, 0);

export function checkList(checks) {
  return h("ul", { class: "checks" }, checks.map((check) => h("li", {}, icons[check.state](),
    h("span", {}, check.state === "skip" ? `${check.name.replace(/ pass$/, "")}, not run` : check.name))));
}

const thinking = (step) => h("div", { class: "think", tabindex: "0", "data-follow": step.state === "live" ? "" : null, role: "region", "aria-label": "What AI is thinking" },
  step.cut && h("p", {}, "Only the newest part is kept."),
  step.text.split(/\n\s*\n/).filter((part) => part.trim()).map((part) => h("p", {}, rich(part.trim()))));

function inside(step) {
  const out = [];
  if (step.files) out.push(h("ul", { class: "paths" }, step.files.map((file) => h("li", {}, h("code", {}, file)))));
  if (step.detail) out.push(h("p", { class: step.state === "bad" ? "output" : "" }, step.detail));
  if (step.text) out.push(thinking(step));
  else if (step.key === "think" && step.state === "live" && !step.detail) out.push(h("p", {}, "This usually takes a minute or two."));
  if (step.code) {
    out.push(h("pre", { class: "code live-code", tabindex: "0", "data-follow": "", "aria-label": "The new code so far" },
      step.code.split("\n").map((line) => h("div", {}, line || " "))));
  }
  if (step.checks && step.state !== "bad") out.push(checkList(step.checks)); // a failed one already says which and why
  return out;
}

function side(step) {
  if (step.state === "wait") return "";
  const more = step.files ? count(step.files.length, "file") : step.lines ? count(step.lines, "line")
    : step.checks && step.state === "ok" ? `${step.checks.filter((check) => check.state === "ok").length} passed` : "";
  return [more && h("span", {}, more), h("time", {}, took(step.seconds))];
}

/** Every step. Later attempts start with a line that says why there is one. */
export function timeline(steps, name) {
  return h("div", { class: "steps" }, steps.map((step, at) => {
    const again = step.attempt > 1 && steps[at - 1]?.attempt !== step.attempt;
    const key = `${name} ${step.key} ${step.attempt}`;
    const body = inside(step);
    const cls = `step is-${step.state}`;
    return [
      again && h("p", { key: `again-${step.attempt}`, class: "again" }, `Attempt ${step.attempt}, after AI got the failed check back`),
      body.length ? fold(key, { title: stepName(step), side: side(step), icon: icons[step.state](), cls, open: step.state === "live" || (step.state === "bad" && !steps[at + 1]?.seconds && steps[at + 1]?.state !== "live") }, () => body)
        : h("div", { key, class: `${cls} flat` }, icons[step.state](), h("span", { class: "fold-title" }, stepName(step)), h("span", { class: "fold-side" }, side(step))),
    ];
  }));
}
