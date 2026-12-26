# Record the AI model, and sign in to Claude from the page

Approved 26 December 2026. Work happens directly on `main`.

## Why

- A reviewer signs off code that an AI wrote. The record should say which model wrote it.
- The app is meant to run in Docker: click a sign-in button, open the link, paste the code, and the container keeps the login in its own volume. Antigravity works that way. Claude should too.

## 1. Record the model

- Every draft stores `model` (the id), `model_name` (what people read) and `effort`, taken from the attempt that produced it.
- Every decision log entry stores `source`, `model` and `effort`.
- The page, `pqshift show` and `pqshift draft` print one line: `Antigravity (Google) · Gemini Helium · high effort`.
- Older drafts say `model not recorded`. Never guess.
- Antigravity: the model it confirms is selected for the session. Its replies have no standard field naming the model that answered.
- Claude API: the model named in the reply. Claude Code: the requested model if its usage report lists it, else the listed model that wrote the most.

## 2. Choose and sign in to Antigravity or Claude

- The page shows both, always, with their sign-in state. Antigravity is the default.
- The choice is saved in `$PQSHIFT_HOME/settings.json`, so it survives a rebuild. `--ai` on the command line still wins until someone picks on the page.
- If the chosen one isn't signed in, pqshift uses the other and says so.
- "Claude" means the API key when one is set, else the Claude Code login.
- Signing in to one does not change the choice.
- Claude Code that is missing or signed out can't be drafted with (it was offered before).
- Claude uses the same link and paste box. A half-copied code can be pasted again without starting over.
- `pqshift login --claude` does the same in a terminal.
- The Docker image includes Claude Code, pinned with checksums and installed without running install scripts. The login lives in the existing `/data` volume.

## Approaches considered

- **Claude API key only.** Smallest, but there is no login button and it is billed per use.
- **Copy logins from the host.** No second sign-in, but the container would no longer own its login.
- **Claude Code in the image (chosen).** Adds about 310 MB. Matches how Antigravity works.

## Not included

- Sign-out buttons. Proof of the model behind each single Antigravity reply. Trusted reviewer keys.

## Plan

- [x] Model record: `ai.Reply`, both providers, `Draft`, `Reviews`, page and command line, with tests.
- [ ] Provider choice: `ai.resolve`, `ai.providers`, saved setting, Claude status check, with tests.
- [ ] Claude sign-in session and web endpoints, with tests against a fake `claude`.
- [ ] Page: one panel with both providers.
- [ ] Docker image, README, and a check in a real container.
