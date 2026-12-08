import { useId } from "react";
import "./artwork-lettering-slider.css";

export function ArtworkLetteringSlider({ value, disabled, onChange }: {
  value?: number;
  disabled?: boolean;
  onChange: (value: number) => void;
}) {
  const input = useId();
  const hint = useId();
  const intensity = value ?? 50;
  return <div className="artwork-lettering-slider">
    <label htmlFor={input}>Lettering integration</label>
    <output htmlFor={input}>{value === undefined ? "Recipe default" : intensity + "%"}</output>
    <input id={input} type="range" min={0} max={100} value={intensity} disabled={disabled}
      aria-describedby={hint} onChange={event => onChange(event.currentTarget.valueAsNumber)} />
    <small id={hint}>Separate title and rules panels ↔ Lettering inside the artwork</small>
  </div>;
}
