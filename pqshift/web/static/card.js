// The shape of every main screen: one title, a few words, one main button, and quiet links below.
import { h, icons } from "./dom.js";
import { fileName, later, store, ui } from "./store.js";
import { track } from "./steps.js";
import { text } from "./text.js";

export function card({ key, file, step, busy, title, body, main, other, links, below }) {
  return h("main", { key, class: "card" },
    step && track(...step),
    file && h("p", { class: "file" }, fileName(file)),
    h("h1", { tabindex: "-1" }, busy && icons.live(), title),
    body && h("div", { class: "body" }, body),
    (main || other) && h("div", { class: "row main-row" }, main, other),
    links && h("nav", { class: "links" }, links),
    below);
}

export const button = (label, onclick, cls = "pri", more = {}) => h("button", { type: "button", class: cls, onclick, disabled: Boolean(ui.sending), ...more }, label);
export const link = (label, onclick) => h("button", { key: label, type: "button", class: "quiet", onclick }, label);
export const show = (kind, item) => () => { ui.sheet = { kind, path: item.path }; store.render(); document.querySelector(".sheet .close")?.focus(); };
export const laterLink = (item) => link(text.links.later, () => later(item, true));
