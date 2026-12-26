// Which AI writes the drafts, and signing in to it.
import { h, icons } from "./dom.js";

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

export const signingIn = (state) => Boolean(state.ai_login?.running || state.ai_setup?.running);
const inUse = (state) => state.ai?.providers?.find((each) => each.in_use);

/** What the button in the top bar says. */
export function aiButton(state) {
  if (!state.ai) return "";
  if (!state.ai.providers.length) return "AI is off";
  const used = inUse(state);
  if (signingIn(state)) return [icons.live(), "Signing in"];
  return [h("i", { class: used ? "dot" : "dot off" }), used ? used.name : "Sign in to AI"];
}

function signIn(state, act) {
  const login = state.ai_login || {};
  const cancel = h("button", { type: "button", class: "sec", onclick: act.cancelLogin }, "Cancel");
  const message = (login.running ? login.message : state.ai_setup?.message) || "Working";
  if (!login.running || login.phase !== "awaiting_code") {
    return h("div", { key: "wait", class: "signin" }, h("p", { class: "with-icon", role: "status" }, icons.live(), message), cancel);
  }
  const url = safeLoginUrl(login.provider, login.auth_url);
  const who = login.provider === "claude" ? "Claude" : "Google";
  return h("form", { key: login.login_id, class: "signin", onsubmit: (event) => {
    event.preventDefault();
    act.submitCode(event.target.elements.code.value, login.login_id);
  } },
  h("ol", {},
    h("li", {}, h("p", {}, `Open the ${who} page and sign in.`),
      url && h("div", { class: "buttons" },
        h("a", { class: "pri", href: url, target: "_blank", rel: "noopener noreferrer" }, `Open ${who} sign-in`),
        h("button", { type: "button", class: "sec", onclick: () => act.copy(url) }, act.copied === url ? "Copied" : "Copy link"))),
    h("li", {}, h("label", {}, h("span", {}, login.provider === "claude" ? "Paste the code it gives you." : "Paste the code it gives you, or the address you ended up on."),
      h("input", { name: "code", type: "text", autocomplete: "off", spellcheck: "false", required: true, "data-role": "login-code" })))),
  login.message && h("p", { class: "soft", role: "status" }, login.message),
  h("div", { class: "buttons" }, h("button", { type: "submit", class: "pri", disabled: Boolean(act.sending) }, "Finish signing in"), cancel));
}

function provider(each, state, act, place) {
  const busy = signingIn(state);
  const button = (label, noBrowser, cls) =>
    h("button", { type: "button", class: cls, disabled: Boolean(act.sending), onclick: () => act.startLogin(each.id, noBrowser) }, label);
  const main = inUse(state) ? "sec" : "pri"; // nothing competes for attention once one AI works
  const api = each.label === "Claude API";
  const buttons = [];
  if (busy) { /* one sign-in at a time, and its own buttons are below */ }
  else if (each.id === "antigravity" && !each.installed) buttons.push(button("Set up and sign in", null, main));
  else if (each.installed && !api) {
    if (each.logged_in) buttons.push(button("Sign in again", null, "link"));
    else {
      buttons.push(button(each.id === "claude" ? "Sign in with Claude" : "Sign in with Google", null, main));
      if (each.id === "antigravity" && !state.ai.headless) buttons.push(button("Use a sign-in link", true, "link"));
    }
  }
  const status = api ? (each.logged_in ? "Using your API key" : each.message)
    : each.logged_in ? (each.account ? `Signed in as ${each.account}` : "Signed in")
      : each.installed ? "Not signed in" : each.id === "claude" ? each.message : "Not set up yet";
  return h("div", { key: each.id, class: "provider" },
    h("label", {}, h("input", { type: "radio", name: `ai-${place}`, checked: each.chosen, disabled: busy, onchange: () => act.chooseAi(each.id) }),
      h("span", {}, h("strong", {}, each.name), h("small", {}, status))),
    h("div", { class: "buttons" }, buttons));
}

/** Both AIs, their logins, and the sign-in in progress. */
export function aiPanel(state, act, place) {
  if (!state.ai?.providers?.length) return h("p", { class: "soft" }, state.ai?.message || "AI is turned off.");
  const error = state.ai_login?.error || state.ai_setup?.error;
  const used = inUse(state);
  return h("div", { class: "ai-panel" },
    h("h2", {}, "AI that writes the fixes"),
    h("p", { class: "soft" }, "pqshift uses the one you pick. If it isn't signed in, it uses the other."),
    state.ai.standing_in_for && used && h("p", { class: "you-text" }, `Using ${used.name} for now, because ${state.ai.standing_in_for} isn't signed in.`),
    h("div", { role: "radiogroup", "aria-label": "AI to use first" }, state.ai.providers.map((each) => provider(each, state, act, place))),
    signingIn(state) && signIn(state, act),
    error && h("p", { class: "bad-text", role: "alert" }, error));
}
