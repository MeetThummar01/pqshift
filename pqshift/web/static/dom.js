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
  if (node.was.v === v) return; // the same description as last time, such as a long diff
  node.was.v = v;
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

const svg = (cls, ...kids) => h("svg", { width: 16, height: 16, viewBox: "0 0 16 16", "aria-hidden": "true", class: `ic ${cls}` }, ...kids);
const line = (d) => () => svg("line", h("path", { d }));

export const icons = {
  ok: () => svg("ok", h("path", { d: "M3.2 8.6l3 3 6.6-7" })),
  bad: () => svg("bad", h("path", { d: "M4 4l8 8M12 4l-8 8" })),
  skip: () => svg("you", h("path", { d: "M3.5 8h9" })),
  wait: () => svg("faint", h("circle", { cx: 8, cy: 8, r: 2 })),
  live: () => svg("live", h("circle", { cx: 8, cy: 8, r: 5.8, class: "track" }), h("path", { d: "M8 2.2A5.8 5.8 0 0 1 13.8 8" })),
  chev: line("M6 3.8L10.2 8 6 12.2"),
  side: line("M2 4.2C2 3 2.8 2.5 4 2.5h8c1.200 0 2 .5 2 1.700v7.600c0 1.200-.8 1.700-2 1.700H4c-1.200 0-2-.5-2-1.700zM6.200 2.700v10.600"),
  diff: line("M8 2.500v6M5 5.500h6M5 12.500h6"),
  aside: line("M2 3h12v3H2zM3.200 6v7h9.600V6M6.500 8.700h3"),
  close: line("M4 4l8 8M12 4l-8 8"),
  right: line("M3 8h10M9 4l4 4-4 4"),
  up: line("M8 13V3M4 7l4-4 4 4"),
};
