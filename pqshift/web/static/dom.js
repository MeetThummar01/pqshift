// A small way to describe the page and update only what changed, so typed text, focus,
// scroll position and open sections survive while the page follows a running job.
// Everything is inserted as text. Code and AI text must never be parsed as HTML.

const SVG = new Set(["svg", "path", "circle"]);

export const h = (tag, props, ...kids) => ({
  tag, props: props || {}, key: props?.key,
  kids: kids.flat(Infinity).filter((kid) => kid !== null && kid !== undefined && kid !== false && kid !== "")
    .map((kid) => (typeof kid === "object" ? kid : { text: String(kid) })),
});

function setProp(node, name, value, before) {
  if (name === "key") return;
  if (name === "checked" || name === "value") {
    if (node[name] !== value) node[name] = value; // these follow the state, whatever the person clicked
  } else if (value === before) {
    return;
  } else if (name === "style") {
    Object.assign(node.style, value);
  } else if (name.startsWith("on")) {
    node[name] = value ?? null;
  } else if (name in node && !SVG.has(node.localName) && typeof value !== "string") {
    node[name] = value ?? false;
  } else if (value === undefined || value === null || value === false) {
    node.removeAttribute(name);
  } else {
    node.setAttribute(name, value);
  }
}

function make(v) {
  if (v.text !== undefined) return document.createTextNode(v.text);
  const node = SVG.has(v.tag) ? document.createElementNS("http://www.w3.org/2000/svg", v.tag) : document.createElement(v.tag);
  node.was = { tag: v.tag, key: v.key, props: {} };
  update(node, v);
  return node;
}

function update(node, v) {
  if (v.text !== undefined) {
    if (node.data !== v.text) node.data = v.text;
    return;
  }
  const old = node.was.props;
  for (const name in old) if (!(name in v.props)) setProp(node, name, undefined, old[name]);
  sync(node, v.kids);
  for (const name in v.props) setProp(node, name, v.props[name], old[name]);
  node.was.props = v.props;
}

const same = (node, v) => (v.text !== undefined ? node.nodeType === 3 : node.was?.tag === v.tag && node.was.key === v.key);

/** Make the children of `parent` match, keeping every node that is still wanted. */
export function sync(parent, kids) {
  const left = [...parent.childNodes];
  const nodes = kids.map((v) => {
    const at = left.findIndex((node) => same(node, v));
    if (at < 0) return make(v);
    const [node] = left.splice(at, 1);
    update(node, v);
    return node;
  });
  for (const node of left) node.remove();
  nodes.forEach((node, at) => {
    if (parent.childNodes[at] !== node) parent.insertBefore(node, parent.childNodes[at] || null);
  });
}

/** Update a part of the page. A box marked data-follow stays at its end unless someone scrolled up. */
export function draw(parent, kids) {
  const before = new Map([...parent.querySelectorAll("[data-follow]")].map((box) =>
    [box, box.scrollHeight - box.scrollTop - box.clientHeight < 30]));
  sync(parent, [kids].flat(Infinity).filter(Boolean));
  for (const box of parent.querySelectorAll("[data-follow]")) if (before.get(box) !== false) box.scrollTop = box.scrollHeight;
}

/** Text where `code` and **bold** look like it. */
export function rich(text) {
  return String(text).split(/(`[^`\n]+`|\*\*[^*\n]+\*\*)/).map((part) =>
    part.length > 2 && part[0] === "`" && part.endsWith("`") ? h("code", {}, part.slice(1, -1))
      : part.length > 4 && part.startsWith("**") && part.endsWith("**") ? h("strong", {}, part.slice(2, -2)) : part);
}

const svg = (size, props, ...kids) => h("svg", { width: size, height: size, viewBox: `0 0 ${size} ${size}`, "aria-hidden": "true", ...props }, ...kids);
const ring = (cls) => h("circle", { cx: 9, cy: 9, r: 7, class: cls });

export const icons = {
  ok: () => svg(18, { class: "ic" }, h("circle", { cx: 9, cy: 9, r: 8, class: "f-ok" }), h("path", { d: "M5.5 9.3l2.4 2.4 4.6-5", class: "s-panel" })),
  live: () => svg(18, { class: "ic spin" }, ring("s-line"), h("path", { d: "M9 2a7 7 0 0 1 7 7", class: "s-live" })),
  wait: () => svg(18, { class: "ic" }, ring("s-line")),
  you: () => svg(18, { class: "ic" }, ring("s-you"), h("circle", { cx: 9, cy: 9, r: 2.6, class: "f-you" })),
  skip: () => svg(18, { class: "ic" }, ring("s-you"), h("path", { d: "M6 9h6", class: "s-you" })),
  bad: () => svg(18, { class: "ic" }, h("circle", { cx: 9, cy: 9, r: 8, class: "f-bad" }), h("path", { d: "M6.2 6.2l5.6 5.6M11.8 6.2l-5.6 5.6", class: "s-panel" })),
  arrow: () => h("svg", { width: 22, height: 12, viewBox: "0 0 22 12", role: "img", "aria-label": "becomes" }, h("path", { d: "M1 6h19M15 1l5 5-5 5", class: "s-ink" })),
};
