export type DataMode = "real" | "sample";

const KEY = "bi-data-mode";

/* The first visit shows the real run. A link can force either view with ?data=sample or ?data=real. */
export function readDataMode(): DataMode {
  try {
    const q = new URLSearchParams(window.location.search).get("data");
    if (q === "sample" || q === "real") return q;
  } catch {
    /* ignore */
  }
  try {
    const s = window.localStorage.getItem(KEY);
    if (s === "sample" || s === "real") return s;
  } catch {
    /* ignore */
  }
  return "real";
}

export function saveDataMode(mode: DataMode) {
  try {
    window.localStorage.setItem(KEY, mode);
  } catch {
    /* ignore */
  }
  try {
    const u = new URL(window.location.href);
    if (u.searchParams.has("data")) {
      u.searchParams.delete("data");
      window.history.replaceState(null, "", u.toString());
    }
  } catch {
    /* ignore */
  }
}
