// Shows what pqshift is doing, step by step.
import { h, icons, rich } from "./dom.js";

// What each step is called while it waits, runs, is done, or failed.
const NAMES = {
  tests: ["Run your tests on the current code", "Running your tests on the current code", "Ran your tests on the current code", "Your tests already fail on the current code"],
  read: ["Read the file and what it connects to", "Reading the file and what it connects to", "Read the file and what it connects to", "Could not read the file"],
  think: ["Think it through", "Thinking it through", "Thought it through", "AI could not finish"],
  write: ["Write the new code", "Writing the new code", "Wrote the new code", "AI could not finish the code"],
  check: ["Check the new code", "Checking the new code", "Checked the new code", "The new code failed a check"],
  apply: ["Save it to your code", "Saving it to your code", "Saved it to your code", "Could not save it"],
  review: ["Your review"],
  get: ["Get the project", "Getting the project", "Got the project", "Could not get the project"],
  scan: ["Look for RSA, ECC and other old crypto", "Looking for RSA, ECC and other old crypto", "Looked for RSA, ECC and other old crypto", "The scan did not finish"],
  triage: ["Let AI read the files it found", "AI is reading the files it found", "AI read the files it found", "AI could not read every file"],
  rank: ["Rank them by risk", "Ranking them by risk", "Ranked them by risk", "Could not rank them"],
};
const STATES = ["wait", "live", "ok", "bad"];

export const clock = (seconds) => {
  const whole = Math.max(1, Math.round(seconds));
  return `${Math.floor(whole / 60)}:${String(whole % 60).padStart(2, "0")}`;
};
export const stepName = (step) => NAMES[step.key]?.[STATES.indexOf(step.state)] || step.key;
export const total = (steps) => steps.reduce((sum, step) => sum + step.seconds, 0);

export function checkList(checks) {
  return h("ul", { class: "checks" }, checks.map((check) => h("li", {}, icons[check.state](),
    h("span", {}, check.state === "skip" ? `${check.name.replace(/ pass$/, "")}, not run` : check.name))));
}

function thinking(step) {
  const box = h("div", { class: "think", tabindex: "0", "data-follow": step.state === "live" ? "" : null, role: "region", "aria-label": "What AI is thinking" },
    step.cut && h("p", { class: "soft" }, "Only the newest part is kept."),
    step.text.split(/\n\s*\n/).filter((part) => part.trim()).map((part) => h("p", {}, rich(part.trim()))));
  return step.state === "live" ? box : h("details", { class: "plain" }, h("summary", {}, "Show the thinking"), box);
}

function inside(step) {
  const out = [];
  if (step.files) out.push(h("p", {}, step.files.map((file, at) => [at > 0 && ", ", h("code", {}, file)])));
  if (step.detail) out.push(h("p", { class: step.state === "bad" ? "output" : "" }, step.detail));
  if (step.text) out.push(thinking(step));
  else if (step.key === "think" && step.state === "live" && !step.detail) out.push(h("p", {}, "This usually takes a minute or two."));
  if (step.code) {
    out.push(h("pre", { class: "code live-code", tabindex: "0", "data-follow": "", "aria-label": "The new code so far" },
      step.code.split("\n").map((line) => h("div", {}, line || " "))));
  }
  if (step.key === "write" && step.lines) out.push(h("p", {}, `${step.lines} line${step.lines === 1 ? "" : "s"}${step.state === "live" ? " so far" : ""}`));
  if (step.checks && step.state !== "bad") out.push(checkList(step.checks)); // a failed one already says which and why
  return out;
}

/** The whole list. Later attempts start with a line that says why there is one. */
export function timeline(steps) {
  return h("ol", { class: "steps" }, steps.map((step, at) => {
    const again = step.attempt > 1 && steps[at - 1]?.attempt !== step.attempt;
    return [
      again && h("li", { key: `again-${step.attempt}`, class: "again" }, `Attempt ${step.attempt}. AI got the failed check back and fixes its code.`),
      h("li", { key: `${step.key}-${step.attempt}`, class: `step is-${step.state}` },
        icons[step.state](), h("span", { class: "name" }, stepName(step)),
        h("time", {}, step.state === "wait" ? "" : clock(step.seconds)),
        h("div", { class: "inside" }, inside(step))),
    ];
  }));
}

/** The bar on top that says what is happening right now. */
export function nowBar(steps, waiting = "Starting") {
  const live = steps.find((step) => step.state === "live");
  return h("div", { class: "now" }, h("span", { role: "status" }, live ? stepName(live) : waiting), h("time", {}, clock(total(steps))));
}
