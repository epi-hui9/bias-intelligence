import type { DataMode } from "../lib/dataMode";

type Props = { value: DataMode; onChange: (mode: DataMode) => void };

/* Switches the ranking between the first full run and the sample data used for layout review. */
export function DataToggle({ value, onChange }: Props) {
  return (
    <div className="seg seg-data" role="group" aria-label="Data source">
      <button type="button" className={value === "real" ? "on" : ""} aria-pressed={value === "real"} title="The first full run, published Dec 2, 2026" onClick={() => onChange("real")}>
        Real run
      </button>
      <button type="button" className={value === "sample" ? "on" : ""} aria-pressed={value === "sample"} title="Sample data for layout review" onClick={() => onChange("sample")}>
        Sample
      </button>
    </div>
  );
}
