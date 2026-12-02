export type SortOrder = "worst" | "best";

const KEY = "bi-sort-order";

/* The real run lists the most biased model first. A link can use ?sort=best for the other order. */
export function readSortOrder(): SortOrder {
  try {
    const q = new URLSearchParams(window.location.search).get("sort");
    if (q === "worst" || q === "best") return q;
  } catch {
    /* ignore */
  }
  try {
    const s = window.localStorage.getItem(KEY);
    if (s === "worst" || s === "best") return s;
  } catch {
    /* ignore */
  }
  return "worst";
}

export function saveSortOrder(order: SortOrder) {
  try {
    window.localStorage.setItem(KEY, order);
  } catch {
    /* ignore */
  }
  try {
    const u = new URL(window.location.href);
    if (u.searchParams.has("sort")) {
      u.searchParams.delete("sort");
      window.history.replaceState(null, "", u.toString());
    }
  } catch {
    /* ignore */
  }
}

export const ORDER_LABEL: Record<SortOrder, string> = { worst: "Most biased first", best: "Least biased first" };
