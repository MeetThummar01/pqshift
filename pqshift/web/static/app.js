import { aiButton, aiPanel } from "./ai.js";
import { draw, h, icons } from "./dom.js";
import { fold } from "./fold.js";
import { listButton, openForm, progressPanel, show, sidebar, toggleList } from "./list.js";
import { isAside, refresh, signingIn, store, ui, upNext } from "./store.js";
import { timeline } from "./steps.js";
import { thread } from "./thread.js";
import { ago, shortName, when } from "./words.js";

const byId = (id) => document.getElementById(id);

// Before a project is open

function startScreen() {
  const { state } = store;
  const failed = state.opening.error;
  const ready = state.ai?.providers?.some((each) => each.in_use);
  return h("main", { key: "start", class: "alone" }, h("div", { class: "column" },
    h("h1", {}, "Find the encryption a quantum computer could break"),
    h("p", { class: "soft" }, "pqshift finds it, AI drafts each fix, and you approve what changes."),
    failed && h("div", { class: "told bad", role: "alert" }, h("p", { class: "lead" }, `Could not open ${shortName(state.opening.target)}.`), h("p", { class: "output" }, failed)),
    openForm("start"),
    h("p", { class: "ai-line" }, h("button", { type: "button", id: "ai-button", class: ready || signingIn(state) ? "ghost" : "sec", popovertarget: "ai-pop" }, aiButton(state)))));
}

const openingScreen = () => h("main", { key: "opening", class: "alone" }, h("div", { class: "column" },
  h("h1", {}, `Opening ${shortName(store.state.opening.target)}`), timeline(store.state.opening.steps || [], "opening")));

// The decision log, and what the scan saw that isn't work

const sheet = (key, title, ...kids) => h("main", { key }, h("header", { class: "bar" }, listButton(), h("h1", {}, title), h("span", { class: "space" }),
  h("button", { type: "button", class: "ghost", onclick: () => show("file") }, "Back to the files")), h("div", { class: "scroll" }, h("div", { class: "column" }, kids)));

function logPane() {
  const { state } = store;
  const signed = { valid: ["Signed", "ok-text"], invalid: ["Invalid signature", "bad-text"], unsigned: ["Not signed", ""] };
  return sheet("log", "Decision log",
    state.log_intact === false && h("p", { class: "bad-text", role: "alert" }, "Someone has edited this log. Don't rely on it."),
    !state.log.length && h("p", { class: "lead" }, "Nothing has been decided yet."),
    h("div", { class: "folds" }, state.log.map((e, at) => {
      const [label, cls] = signed[e.signature_status] || signed.unsigned;
      const facts = [["When", when(e.time)], ["File", h("code", {}, e.path)], ["Who", e.by], ["AI model", e.model], ["Signature", label], ["Reason", e.reason]];
      return fold(`log ${e.draft} ${e.event} ${state.log.length - at}`, { title: [e.event[0].toUpperCase() + e.event.slice(1), h("small", {}, String(e.path).split("/").at(-1))],
        side: [e.signature_status === "invalid" && h("span", { class: cls }, label), h("span", {}, ago(e.time))] },
      () => h("dl", {}, facts.filter(([, value]) => value).map(([name, value]) => [h("dt", {}, name), h("dd", {}, value)])));
    })));
}

const otherPane = () => sheet("other", "Other things the scan saw", h("p", { class: "lead" }, "None of this is work for you right now."),
  h("div", { class: "folds" }, store.state.aside.filter((group) => group.rows.length).map((group) => fold(`other ${group.title}`, { title: group.title.replace(/ \(\d+\)$/, ""), side: /\((\d+)\)$/.exec(group.title)?.[1] },
    () => h("ul", { class: "found" }, group.rows.map((each) => h("li", {}, h("p", {}, each.text), h("small", {}, each.files.slice(0, 4).join(", "), each.count > 4 && ` and ${each.count - 4} more`))))))));

// Everything

function drawNotice() {
  const { state } = store;
  const note = state?.project && state.note && state.note !== state.ai?.message && state.note !== ui.seenNote ? state.note : "";
  const text = ui.notice || note;
  const button = (label, onclick) => h("button", { type: "button", class: "ghost", onclick }, label);
  byId("notice").hidden = !text;
  byId("notice").classList.toggle("bad", Boolean(ui.notice && !ui.undo));
  draw(byId("notice"), text && [h("span", {}, text), ui.undo && button("Undo", ui.undo),
    h("button", { type: "button", class: "icon", "aria-label": "Close this message", onclick: () => {
      if (!ui.notice) ui.seenNote = note;
      Object.assign(ui, { notice: "", undo: null });
      render();
    } }, icons.close())]);
}

function render() {
  const { state } = store;
  drawNotice();
  if (!state) return;
  const screen = state.opening.running ? "opening" : state.project ? "files" : "start";
  document.body.dataset.screen = screen;
  draw(byId("ai-pop"), aiPanel(state));
  if (screen === "files") {
    if (!state.items.some((item) => item.path === ui.selected)) ui.selected = (upNext() || state.items.find((item) => !isAside(item)) || state.items[0])?.path ?? null;
    draw(byId("project-pop"), openForm("pop"));
    draw(byId("progress-pop"), progressPanel());
  }
  const item = state.items.find((each) => each.path === ui.selected);
  draw(byId("app"), screen === "opening" ? openingScreen() : screen === "start" ? startScreen()
    : h("div", { key: "files", class: `files${ui.side ? "" : " no-list"}` }, sidebar(),
      h("button", { type: "button", class: "scrim", hidden: !ui.drawer, "aria-label": "Close the list", onclick: toggleList }),
      ui.view === "log" ? logPane() : ui.view === "other" ? otherPane() : thread(item, listButton())));
  document.title = screen === "opening" ? "Opening | pqshift" : state.project ? `${state.project} | pqshift` : "pqshift";
}

store.render = render;
document.addEventListener("keydown", (event) => {
  if (event.key !== "Escape" || !(ui.drawer || ui.sheet)) return;
  Object.assign(ui, { drawer: false, sheet: false });
  render();
});
document.addEventListener("visibilitychange", () => { if (!document.hidden) refresh(); });
refresh();
