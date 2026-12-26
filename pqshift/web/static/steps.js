// The work of pqshift and AI, one line per step. The running step is open, a finished one closes itself.
import { h, icons, rich } from "./dom.js";
import { fold } from "./fold.js";
import { checkText, text, took } from "./text.js";

const words = text.steps;
export const total = (steps) => steps.reduce((sum, step) => sum + step.seconds, 0);
export const liveStep = (steps) => steps.find((step) => step.state === "live");

export const checkList = (checks) => h("ul", { class: "checks" }, checks.map((check) => h("li", {}, icons[check.state](),
  h("span", {}, checkText(check.name, check.state),
    check.state === "bad" && check.detail && h("pre", { class: "output" }, check.detail)))));

function inside(step) {
  const out = [];
  if (step.files) out.push(h("ul", {}, step.files.map((file) => h("li", {}, h("code", {}, file)))));
  if (step.state === "bad" && step.detail) out.push(h("p", {}, words.output), h("pre", { class: "output" }, step.detail));
  if (step.text) {
    out.push(h("p", {}, words.thinking), h("div", { class: "think", tabindex: "0", "data-follow": step.state === "live" ? "" : null },
      step.cut && h("p", {}, words.cut), step.text.split(/\n\s*\n/).filter((part) => part.trim()).map((part) => h("p", {}, rich(part.trim())))));
  }
  if (step.code) out.push(h("pre", { class: "code", tabindex: "0", "data-follow": "" }, step.code));
  if (step.checks && step.state !== "bad") out.push(checkList(step.checks));
  return out;
}

const side = (step) => step.state !== "wait" && h("time", {}, took(step.seconds));

export function timeline(steps, name) {
  return h("div", { class: "steps" }, steps.map((step, at) => {
    const key = `${name} ${step.key} ${step.attempt}`;
    const body = inside(step);
    const title = step.state === "bad" ? `${words[step.key]}: ${words.error}` : words[step.key];
    const last = !steps.slice(at + 1).some((each) => each.state !== "wait");
    return [
      step.attempt > 1 && steps[at - 1]?.attempt !== step.attempt && h("p", { key: `again-${step.attempt}`, class: "again" }, words.attempt(step.attempt)),
      body.length ? fold(key, { title, side: side(step), icon: icons[step.state](), cls: `step is-${step.state}`, open: step.state === "live" || (step.state === "bad" && last) }, () => body)
        : h("div", { key, class: `flat step is-${step.state}` }, icons[step.state](), h("span", { class: "fold-title" }, title), h("span", { class: "fold-side" }, side(step))),
    ];
  }));
}

/** How far the work is, as a row of short bars. */
export const track = (at, all) => h("div", { class: "track-row", role: "progressbar", "aria-valuemin": 0, "aria-valuemax": all, "aria-valuenow": at },
  Array.from({ length: all }, (_, each) => h("i", { class: each < at ? "full" : "" })));
