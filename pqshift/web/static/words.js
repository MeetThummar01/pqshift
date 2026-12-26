// Times, dates and counts, in words.
export const count = (n, one, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;
export const when = (time) => new Date(time).toLocaleString([], { dateStyle: "medium", timeStyle: "short" });
export const day = (iso) => new Date(`${iso}T12:00`).toLocaleDateString([], { day: "numeric", month: "short", year: "numeric" });

export function took(seconds) {
  const whole = Math.max(1, Math.round(seconds));
  return whole < 60 ? `${whole}s` : `${Math.floor(whole / 60)}m ${whole % 60}s`;
}

export function ago(time) {
  const minutes = Math.floor((Date.now() - new Date(time)) / 60000);
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${count(minutes, "minute")} ago`;
  if (minutes < 60 * 24) return `${count(Math.floor(minutes / 60), "hour")} ago`;
  if (minutes < 60 * 24 * 14) return `${count(Math.floor(minutes / 60 / 24), "day")} ago`;
  return `on ${new Date(time).toLocaleDateString([], { day: "numeric", month: "short", year: "numeric" })}`;
}

export function shortName(target) {
  const parts = String(target || "").replace(/\.git$/, "").split(/[\\/]+/).filter(Boolean);
  return /github\.com/.test(target) ? parts.slice(-2).join("/") : parts.at(-1) || "the project";
}
