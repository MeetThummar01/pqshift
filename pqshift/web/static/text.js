// All the sentences on the page, in one place. They follow ASD-STE100 (Simplified Technical English).
// tests/test_page_text.py examines this file: short sentences, active voice, no contractions, no "-ing" verbs.

const many = (n, one, more = `${one}s`) => `${n} ${n === 1 ? one : more}`;
const list = (names) => (names.length < 2 ? names.join("") : `${names.slice(0, -1).join(", ")} and ${names.at(-1)}`);

export const text = {
  tabs: { start: "Project", you: "For you", ai: "For AI", status: "Status", settings: "Settings" },

  start: {
    title: "Select a project",
    body: "pqshift finds encryption that a quantum computer can break.",
    field: "GitHub link or folder",
    open: "Open",
    before: "Your last projects",
    examples: "Examples",
    remove: (name) => `Remove ${name} from this list`,
    failed: (name) => `pqshift cannot open ${name}.`,
    opened: (time) => `Last use: ${time}`,
    workspace: "Your folder",
    sample: "Sample bank",
  },

  opening: { get: "pqshift gets the project", scan: "pqshift looks for old encryption", triage: "AI reads the files", rank: "pqshift finds the most important files" },
  stopped: "The work stopped",

  // One decision at a time
  you: {
    first: "AI changed this file",
    firstBody: "Examine the change. Then make a decision.",
    start: "Start",
    ask: "Is this correct?",
    yes: "Yes",
    no: "No",
    back: "Go back",
    end: "Do you approve this change?",
    approve: "Approve",
    sendBack: "Send back to AI",
    rejectStart: "Reject",
    name: "Your name",
    nameKnown: (name) => `You approve as ${name}.`,
    change: "Change the name",
    checks: (n) => `${many(n, "check")} found no errors.`,
    noTests: "The project tests did not run.",
    tasks: (n) => `There ${n === 1 ? "is" : "are"} ${many(n, "task")} before the release.`,
    wish: "What must AI change?",
    wishField: "Write your instruction for AI",
    wishWithoutAI: "What is incorrect?",
    about: "This is the point:",
    send: "Send to AI",
    only: "Reject only",
    checking: "pqshift does the checks again",
    saving: "pqshift saves the new code",
    failed: "AI did not find a correct solution",
    failedBody: (n) => `AI made ${many(n, "version")} and each version had an error. Your code did not change.`,
    stopped: "AI stopped",
    stoppedBody: "The change is not complete. Your code did not change.",
    again: "Start AI again",
    done: "The change is in your code",
    showTasks: "Show the tasks", hideTasks: "Hide the tasks",
    next: "Go to the next decision",
    none: "You have no decisions",
    noneBody: "Let AI change the next file.",
    noneWorking: (n) => `AI works on ${many(n, "file")}. You get a decision when AI is ready.`,
    toAI: "Go to the next file",
    toWork: "Show the work of AI",
  },

  // One file at a time
  ai: {
    title: "Let AI change this file?",
    risk: (old, signs) => (signs
      ? `This file uses ${list(old)}. With a quantum computer, a person can make false signatures.`
      : `This file uses ${list(old)}. With a quantum computer, a person can read the data.`),
    data: (what) => `Data: ${what}`,
    safe: "Your code does not change before you approve.",
    go: "Start AI",
    again: "Start AI again",
    sentBack: (name) => `${name} rejected the last version:`,
    person: "You must change this file",
    personBody: "AI cannot change this file.",
    next: "Go to the next file",
    working: { tests: "pqshift does the project tests", read: "AI reads the file", think: "AI thinks about the change", write: "AI writes the new code", check: "pqshift does the checks" },
    begins: "AI starts",
    time: (time) => `Time: ${time}`,
    wait: "This work can continue for some minutes. You can do other work.",
    ready: "The new code is ready",
    decide: "Make a decision",
    signIn: "Sign in to AI",
    signInBody: "AI writes the new code. First, sign in.",
    signInGo: "Go to the sign-in",
    off: "AI is off",
    none: "There are no more files for AI",
    noneBody: "Look at the status of your project.",
    toStatus: "Show the status",
  },

  links: { code: "Show the code", details: "Show the details", steps: "Show the steps", noSteps: "Hide the steps", later: "Do this later", close: "Close" },
  later: (name) => `${name} is now in the list "Later".`,
  undo: "Undo",

  steps: {
    tests: "Project tests", read: "Read the file", think: "Think about the change", write: "Write the new code", check: "Do the checks", apply: "Save the new code", review: "Your decision",
    get: "Get the project", scan: "Look for old encryption", triage: "Read the files", rank: "Find the most important files",
    attempt: (n) => `Version ${n}. The checks found an error in the last version.`,
    files: (n) => many(n, "file"), lines: (n) => many(n, "line"), passed: (n) => many(n, "check"),
    error: "Error", output: "Text from the program:", cut: "The page shows only the last part.",
    thinking: "Text from AI:",
  },

  // What each check does. pqshift and older drafts name them differently.
  checks: [
    [/^It is (?:valid|a valid)/, "The code has no format errors.", "code format"],
    [/^Other code can still call it/, "Other files can use the new code.", "use by other files"],
    [/^No unexpected/, "The code does no new and dangerous operations.", "dangerous operations"],
    [/^RSA and ECC no longer/, "New data does not use old encryption.", "old encryption"],
    [/^The setting turns on/, "The setting starts post-quantum protection.", "post-quantum setting"],
    [/^Build files only/, "The build files get only known libraries.", "libraries"],
    [/^The build file edits fit/, "The changes agree with the build files.", "build files"],
    [/^The scanner agrees/, "The scan finds no old encryption for new data.", "scan for old encryption"],
    [/^The project's tests/, "The project tests show no errors.", "project tests"],
  ],
  checkFailed: "This check found an error:",
  checkSkipped: "This check did not run:",

  details: {
    checks: "Checks", notes: "Notes from AI", history: "Steps of the work", tasks: "Tasks before the release", why: "Why this is important", where: "Old encryption in this file", what: "Necessary change",
    owner: "Owner", by: (who) => `${who} wrote the new code.`, noHistory: "pqshift has no record of the steps.",
    approved: (who, time) => `${who} approved the change: ${time}.`,
    oldRecords: (old) => `The code uses ${list(old)} only to read old data. Encrypt or sign the old data again.`,
    until: (year, signs) => (signs ? `The signatures must be safe until ${year}.` : `The data must be secret until ${year}.`),
    quantum: (year) => `A quantum computer can possibly break the old encryption in ${year}.`,
    sensitivity: { restricted: "The data is very sensitive.", confidential: "The data is confidential.", internal: "The data is internal.", public: "The data is public." },
    exposure: { external: "The data goes through the public internet.", partner: "A different company also gets the data.", internal: "The data stays in the company." },
    unknown: "pqshift does not know this data. It uses the highest sensitivity.",
    points: (n) => `The importance is ${n} of 100.`,
    line: (n) => `Line ${n}`, inFile: (file, n) => `${file}, line ${n}`,
    back: "Put it back in the list", go: "Go to this file",
  },

  status: {
    title: (done, all) => `${done} of ${many(all, "file")} ${done === 1 ? "is" : "are"} safe`,
    open: "Files that are not safe", you: "For you", working: "AI works on these", now: "Do first", next: "Do second", rest: "Do last", done: "Safe files", later: "Later",
    records: "Dates and records",
    tasks: "Tasks before the release", dates: "Dates", log: "Record of decisions", other: "Other results of the scan", plan: "Download the plan",
    dateLine: (label, date) => `${label}: ${date}`,
    labels: { priority: "First files", final: "All other files" },
    dateState: { Done: "Complete.", "On track": "There is sufficient time.", "At risk": "There is possibly not sufficient time.", Overdue: "The date is in the past." },
    dateCount: (done, all) => `${done} of ${all} are safe.`,
    broken: "A person changed the record of decisions. Do not use it as evidence.",
    noLog: "There are no decisions.",
    quote: "This is the text of the scan tool:",
    more: (n) => `and ${n} more`,
  },
  log: {
    "draft saved": "AI wrote new code", "approved and applied": "Approved", rejected: "Rejected",
    when: "Time", file: "File", who: "Person", model: "AI model", signature: "Signature", reason: "Cause",
    valid: "Correct", invalid: "Incorrect", unsigned: "None",
  },

  settings: {
    ai: "AI", project: "Project", tests: "Project tests",
    aiBody: "Select the AI that you want to use.",
    standIn: (used, chosen) => `pqshift uses ${used}, because you are not signed in to ${chosen}.`,
    signedIn: (who) => (who ? `You are signed in as ${who}.` : "You are signed in."),
    signedOut: "You are not signed in.", absent: "This AI is not installed.", key: "pqshift uses your API key.",
    signIn: (name) => `Sign in to ${name}`, signInAgain: "Sign in again", install: "Install and sign in", link: "Use a sign-in link",
    open: (who) => `Open the ${who} page and sign in.`, openGo: (who) => `Open the ${who} page`,
    copy: "Copy the link", copied: "Copied", code: "Enter the code that the page gives you.", finish: "Complete the sign-in", cancel: "Stop",
    inProgress: "The sign-in is in progress.", noCopy: "The browser did not copy the link. Copy the link of the button.",
    testsOn: "Do the project tests on new code",
    testsBody: "The tests run the code of the project on this computer. Set this to on only for a project that you trust.",
    on: "On", off: "Off", none: "Not signed in",
  },

  code: { title: "Changes", added: (n) => `${many(n, "new line")}`, removed: (n) => `${many(n, "removed line")}` },
  offline: "The page has no connection to pqshift. Make sure that pqshift is on.",
  failedRequest: (status) => `pqshift did not accept the request (${status}).`,
  aiReads: "AI reads the files",
  time: {
    seconds: (n) => `${n} s`, minutes: (m, s) => `${m} min ${s} s`,
    now: "now", ago: (n, unit) => `${many(n, unit)} ago`,
  },
};

export function took(seconds) {
  const whole = Math.max(1, Math.round(seconds));
  return whole < 60 ? text.time.seconds(whole) : text.time.minutes(Math.floor(whole / 60), whole % 60);
}
export const day = (time) => new Date(time).toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric" });
export function ago(time) {
  const minutes = Math.floor((Date.now() - new Date(time)) / 60000);
  if (minutes < 1) return text.time.now;
  if (minutes < 60) return text.time.ago(minutes, "minute");
  if (minutes < 60 * 24) return text.time.ago(Math.floor(minutes / 60), "hour");
  if (minutes < 60 * 24 * 14) return text.time.ago(Math.floor(minutes / 60 / 24), "day");
  return day(time);
}
export function shortName(target) {
  const parts = String(target || "").replace(/\.git$/, "").split(/[\\/]+/).filter(Boolean);
  return parts.at(-1) || "";
}
export function checkText(name, state) {
  const [, sentence, short] = text.checks.find(([pattern]) => pattern.test(name)) || [null, name, name];
  const start = { bad: text.checkFailed, skip: text.checkSkipped }[state];
  return start ? `${start} ${short}.` : sentence;
}
