// The list of files, and what opens from it.
import { aiButton } from "./ai.js";
import { h, icons } from "./dom.js";
import { about, fileName, flip, folderHint, forget, groups, isOpen, kept, openProject, page, pick, recents, store, ui } from "./store.js";
import { ago, day, shortName } from "./words.js";

const narrow = matchMedia("(max-width: 860px)");

export function toggleList() {
  if (narrow.matches) ui.drawer = !ui.drawer;
  else kept.set("side", ui.side = !ui.side);
  store.render();
}

export const listButton = () => h("button", { type: "button", class: "icon list-button", "aria-label": "Show or hide the files", onclick: toggleList }, icons.side());

function mark(item, group) {
  if (group === "working") return icons.live();
  if (group === "done") return icons.ok();
  if (group !== "you") return null;
  const wrong = store.state.jobs[item.path]?.error || item.draft?.status === "failed";
  return h("i", { class: wrong ? "dot bad" : "dot you", title: wrong ? "The draft failed" : "Ready for your review" });
}

const row = (item, group) => {
  const hint = folderHint(item);
  return h("li", { key: item.path }, h("button", { type: "button", class: "row", title: [item.path, about(item)].filter(Boolean).join("\n"),
    "aria-current": item.path === ui.selected && ui.view === "file" ? "true" : null, onclick: () => pick(item.path) },
  h("span", { class: "row-name" }, fileName(item), hint && h("small", {}, ` ${hint}`)), mark(item, group)));
};

export function sidebar() {
  const { state } = store;
  const all = groups();
  const first = ["now", "next", "later"].find((key) => all[key].length); // the most urgent ones are open, the rest wait behind a line
  const group = (key, title, open) => {
    const id = `list ${key}`;
    const holds = all[key].some((item) => item.path === ui.selected);
    const shown = isOpen(id, open || holds);
    return all[key].length > 0 && h("section", { key },
      h("button", { type: "button", class: "group", "aria-expanded": String(shown), onclick: () => flip(id, !shown) }, title, h("span", {}, all[key].length), icons.chev()),
      shown && h("ul", {}, all[key].map((item) => row(item, key))));
  };
  const done = all.done.length, files = state.items.length;
  return h("nav", { key: "list", class: ui.drawer ? "list out" : "list", "aria-label": "Files" },
    h("header", { class: "bar" },
      h("button", { type: "button", class: "project", popovertarget: "project-pop" }, h("span", {}, state.project), icons.chev()),
      h("button", { type: "button", class: "icon", "aria-label": "Hide the files", onclick: toggleList }, icons.side())),
    h("div", { class: "groups" },
      state.ai_triage?.running && h("p", { class: "triage", role: "status" }, icons.live(), state.ai_triage.message || "AI is reading the files"),
      group("you", "Needs you", true), group("working", "AI is working", true),
      group("now", "Fix now", first === "now"), group("next", "Fix next", first === "next"), group("later", "Can wait", first === "later"),
      group("done", "Upgraded", false), group("aside", "Set aside", false)),
    h("footer", {},
      state.log_intact === false && h("button", { type: "button", class: "foot bad-text", onclick: () => show("log") }, "Someone edited the decision log"),
      h("button", { type: "button", class: "foot", popovertarget: "progress-pop" },
        h("span", {}, `${done} of ${files} upgraded`), h("span", { class: "meter" }, h("i", { style: { width: `${files ? (100 * done) / files : 0}%` } }))),
      h("button", { type: "button", class: "foot", id: "ai-button", popovertarget: "ai-pop" }, aiButton(state))));
}

export function show(view) {
  document.querySelectorAll("[popover]:popover-open").forEach((box) => box.hidePopover());
  Object.assign(ui, { view, drawer: false, sheet: false });
  store.render();
}

export function progressPanel() {
  const { state } = store;
  const ms = state.milestones;
  const others = state.aside.reduce((sum, group) => sum + group.rows.length, 0);
  return [
    ms?.items?.length > 0 && h("div", { key: "milestones", id: "milestones" },
      ms.items.map((each) => h("p", { key: each.key }, h("strong", {}, `${each.label} by ${day(each.deadline)}`),
        h("span", { class: { "At risk": "you-text", Overdue: "bad-text" }[each.status] || "soft" }, `${each.upgraded} of ${each.total} upgraded. ${each.status}.`))),
      h("p", { class: "soft small" }, ms.notice)),
    h("div", { key: "more", class: "menu" },
      h("button", { type: "button", onclick: () => show("log") }, "Decision log", h("span", {}, state.log.length)),
      others > 0 && h("button", { type: "button", onclick: () => show("other") }, "Other things the scan saw", h("span", {}, others)),
      h("a", { href: "/plan.md", download: "" }, "Download the plan")),
  ];
}

// Opening a project

/** Where the person left off comes first, then other things to try. */
export function openForm(where) {
  const past = recents().filter((each) => where === "start" || each.name !== store.state.project);
  const known = new Set(recents().map((each) => each.target));
  const other = [
    page.workspace && ["Your mounted folder", page.workspace],
    page.sample && ["Sample bank", page.sample, "A small made-up bank to try it on"],
    ["open-bank-oss", "https://github.com/JiRaska/open-bank-oss", "A public banking project on GitHub"],
  ].filter((each) => each && !known.has(each[1]));
  const target = (key, name, note, to, end) => h("li", { key },
    h("button", { type: "button", class: "target", onclick: () => openProject(to) }, h("span", {}, h("strong", {}, name), h("small", {}, note)), icons.right()), end);
  return h("div", { key: `open-${where}`, class: "open-form" },
    h("form", { class: "composer one-line", onsubmit: (event) => {
      event.preventDefault();
      openProject(event.target.elements.target.value.trim());
    } },
    h("input", { id: `target-${where}`, name: "target", "aria-label": "Folder or GitHub link", autocomplete: "off", spellcheck: "false", required: true, placeholder: "Paste a GitHub link or a folder" }),
    h("button", { type: "submit", class: "pri" }, "Scan it")),
    past.length > 0 && h("section", { key: "past" }, h("h2", {}, "Pick up where you left off"), h("ul", {}, past.map((each) =>
      target(each.target, shortName(each.name), `Opened ${ago(each.time)}`, each.target,
        h("button", { type: "button", class: "icon", "aria-label": `Remove ${each.name} from this list`, title: "Remove from this list", onclick: () => forget(each.target) }, icons.close()))))),
    other.length > 0 && h("section", { key: "other" }, h("h2", {}, where === "pop" ? "Open another project" : past.length ? "Or open" : "Or start with"), h("ul", {}, other.map(([name, to, note]) => target(to, name, note || to, to)))));
}

