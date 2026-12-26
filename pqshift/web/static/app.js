// One place at a time: what the person decides, what AI does, the status, and the settings.
import { button, card, link } from "./card.js";
import { draw, h, icons } from "./dom.js";
import { closeSheet, sheet } from "./sheet.js";
import { openForm, settingsScreen, statusScreen } from "./status.js";
import { liveStep, timeline } from "./steps.js";
import { go, groups, refresh, store, ui } from "./store.js";
import { shortName, text } from "./text.js";
import { aiScreen } from "./work.js";
import { youScreen } from "./you.js";

const byId = (id) => document.getElementById(id);

function top() {
  const { state } = store;
  const all = state.project ? groups() : null;
  const tab = (key, side) => h("button", { key, type: "button", "aria-current": ui.tab === key ? "page" : null, onclick: () => go(key, key === "you" ? { you: null } : {}) }, text.tabs[key], side);
  return h("header", { key: "top", class: "top" }, h("nav", {},
    !all && h("button", { key: "start", type: "button", "aria-current": ui.tab ? null : "page", onclick: () => go(null) }, text.tabs.start),
    all && tab("you", all.you.length > 0 && h("b", { class: "badge" }, all.you.length)),
    all && tab("ai", all.working.length > 0 && icons.live()),
    all && tab("status"), tab("settings")));
}

function openingScreen() {
  const steps = store.state.opening.steps || [];
  const live = liveStep(steps);
  return card({ key: "opening", step: [Math.max(steps.indexOf(live), 0) + 1, Math.max(steps.length, 1)], busy: true, title: text.opening[live?.key] || text.opening.get, body: h("p", { class: "soft" }, shortName(store.state.opening.target)),
    links: link(ui.steps ? text.links.noSteps : text.links.steps, () => { ui.steps = !ui.steps; store.render(); }), below: ui.steps && timeline(steps, "opening") });
}

function startScreen() {
  const { opening } = store.state;
  return card({ key: "start", title: text.start.title, body: [opening.error ? [h("p", { class: "bad-text", role: "alert" }, text.start.failed(shortName(opening.target))), h("p", { class: "output soft" }, opening.error)] : h("p", {}, text.start.body), openForm()] });
}

function drawNotice() {
  const close = () => { Object.assign(ui, { notice: "", undo: null }); render(); };
  byId("notice").hidden = !ui.notice;
  byId("notice").classList.toggle("bad", Boolean(ui.notice && !ui.undo));
  draw(byId("notice"), ui.notice && [h("span", {}, ui.notice), ui.undo && button(text.undo, ui.undo, "quiet"), h("button", { type: "button", class: "icon", "aria-label": text.links.close, onclick: close }, icons.close())]);
}

function render() {
  const { state } = store;
  drawNotice();
  if (!state) return;
  if (state.project && !ui.tab) ui.tab = groups().you.length ? "you" : "ai";
  if (!state.project && ui.tab !== "settings") ui.tab = null;
  const opening = state.opening.running;
  const screen = opening ? openingScreen() : ui.tab === "settings" ? settingsScreen() : !state.project ? startScreen()
    : { you: youScreen, ai: aiScreen, status: statusScreen }[ui.tab]();
  const over = !opening && state.project ? sheet() : null;
  draw(byId("app"), [!opening && h("div", { key: "page", inert: Boolean(over) }, top(), screen), opening && screen, over]);
  document.body.classList.toggle("locked", Boolean(over));
  const waiting = state.project && !opening ? groups().you.length : 0;
  document.title = waiting ? `(${waiting}) pqshift` : "pqshift";
}

store.render = render;
document.addEventListener("keydown", (event) => { if (event.key === "Escape" && ui.sheet) closeSheet(); });
document.addEventListener("visibilitychange", () => { if (!document.hidden) refresh(); });
refresh();
