// One line that opens. Everything that isn't needed right now sits behind one.
import { h, icons } from "./dom.js";
import { flip, isOpen } from "./store.js";

/** `side` is a short summary on the right, so most people never have to open the line. */
export function fold(key, { title, side, icon, open = false, cls = "" }, inside) {
  const shown = isOpen(key, open);
  return h("section", { key, class: `fold ${cls}${shown ? " open" : ""}` },
    h("button", { type: "button", class: "fold-head", "aria-expanded": String(shown), onclick: () => flip(key, !shown) },
      icon, h("span", { class: "fold-title" }, title), side && h("span", { class: "fold-side" }, side), icons.chev()),
    shown && h("div", { class: "fold-body" }, inside()));
}
