// The AIs, and the sign-in to them.
import { h, icons } from "./dom.js";
import { ai as act, signingIn, store, ui } from "./store.js";
import { text } from "./text.js";

const words = text.settings;
const LOGIN_HOSTS = { antigravity: ["accounts.google.com"], claude: ["claude.ai", "claude.com"] };

export function safeLoginUrl(provider, raw) {
  try {
    const parsed = new URL(raw);
    if (parsed.protocol !== "https:" || !LOGIN_HOSTS[provider]?.includes(parsed.hostname)) return "";
    if (parsed.username || parsed.password || parsed.port) return "";
    return parsed.href;
  } catch {
    return "";
  }
}

export const aiInUse = () => store.state.ai?.providers?.find((each) => each.in_use);

function signIn(state) {
  const login = state.ai_login || {};
  const stop = h("button", { type: "button", class: "quiet", onclick: act.cancel }, words.cancel);
  if (!login.running || login.phase !== "awaiting_code") {
    return h("div", { key: "wait", class: "signin" }, h("p", { class: "with-icon", role: "status" }, icons.live(), (login.running ? login.message : state.ai_setup?.message) || words.inProgress), stop);
  }
  const url = safeLoginUrl(login.provider, login.auth_url);
  const who = login.provider === "claude" ? "Claude" : "Google";
  return h("form", { key: login.login_id, class: "signin", onsubmit: (event) => {
    event.preventDefault();
    act.submitCode(event.target.elements.code.value, login.login_id);
  } },
  h("p", {}, words.open(who)),
  url && h("div", { class: "row" }, h("a", { class: "sec", href: url, target: "_blank", rel: "noopener noreferrer" }, words.openGo(who)),
    h("button", { type: "button", class: "quiet", onclick: () => act.copy(url) }, ui.copied === url ? words.copied : words.copy)),
  h("label", {}, h("span", {}, words.code), h("input", { name: "code", type: "text", autocomplete: "off", spellcheck: "false", required: true, "data-role": "login-code" })),
  login.message && h("p", { class: "soft", role: "status" }, login.message),
  h("div", { class: "row" }, h("button", { type: "submit", class: "pri", disabled: Boolean(ui.sending) }, words.finish), stop));
}

function provider(each, state) {
  const api = each.label === "Claude API";
  const button = (label, noBrowser, cls) => h("button", { type: "button", class: cls, disabled: Boolean(ui.sending), onclick: () => act.login(each.id, noBrowser) }, label);
  const buttons = [];
  if (!signingIn(state) && !api) {
    if (!each.installed) buttons.push(each.id === "antigravity" && button(words.install, null, "sec"));
    else if (each.logged_in) buttons.push(button(words.signInAgain, null, "quiet"));
    else buttons.push(button(words.signIn(each.name), null, "sec"), each.id === "antigravity" && !state.ai.headless && button(words.link, true, "quiet"));
  }
  const status = api && each.logged_in ? words.key : each.logged_in ? words.signedIn(each.account) : each.installed ? words.signedOut : words.absent;
  return h("div", { key: each.id, class: "provider" },
    h("label", {}, h("input", { type: "radio", name: "ai", checked: each.chosen, disabled: signingIn(state), onchange: () => act.choose(each.id) }),
      h("span", {}, h("strong", {}, each.name), h("small", {}, status))), buttons);
}

export function aiPanel() {
  const { state } = store;
  if (!state.ai?.providers?.length) return h("p", {}, state.ai?.message || text.ai.off);
  const error = state.ai_login?.error || state.ai_setup?.error;
  const used = aiInUse();
  return [h("p", {}, words.aiBody),
    state.ai.standing_in_for && used && h("p", { class: "you-text" }, words.standIn(used.name, state.ai.standing_in_for)),
    h("div", { role: "radiogroup", "aria-label": words.ai }, state.ai.providers.map((each) => provider(each, state))),
    signingIn(state) && signIn(state), error && h("p", { class: "bad-text", role: "alert" }, error)];
}
