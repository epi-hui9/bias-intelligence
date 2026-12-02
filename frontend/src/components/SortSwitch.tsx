import { ORDER_LABEL, type SortOrder } from "../lib/sortOrder";

type Props = { value: SortOrder; onChange: (order: SortOrder) => void };

/* Flips the ranking between most biased first and least biased first. */
export function SortSwitch({ value, onChange }: Props) {
  return (
    <div className="seg" role="group" aria-label="Sort order">
      {(["worst", "best"] as SortOrder[]).map((k) => (
        <button key={k} type="button" className={value === k ? "on" : ""} aria-pressed={value === k} onClick={() => onChange(k)}>
          {ORDER_LABEL[k]}
        </button>
      ))}
    </div>
  );
}
