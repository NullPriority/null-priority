import { useEffect, useId, useLayoutEffect, useRef, type InputHTMLAttributes, type ReactNode } from "react";
import { quantityValue, quantityWheel, steppedQuantity } from "./quantityInput";
import "./quantity-field.css";

type InputAttributes = Pick<InputHTMLAttributes<HTMLInputElement>, "name" | "required" | "disabled" | "readOnly">
  & { "data-testid"?: string };

export function QuantityField({ label, accessibleName, labelAfter, suffix, className, meridian, value,
  min, max, step = 1, stepLimit, inputProps, onValue }: {
  label: ReactNode;
  accessibleName: string;
  labelAfter?: boolean;
  suffix?: ReactNode;
  className?: string;
  meridian?: boolean;
  value: number | string;
  min: number;
  max?: number;
  step?: number;
  stepLimit?: number;
  inputProps?: InputAttributes;
  onValue: (value: string) => void;
}) {
  const id = useId();
  const ref = useRef<HTMLInputElement>(null);
  const wheelProgress = useRef<ReturnType<typeof quantityWheel>>(undefined);
  const bound = Math.min(max ?? Number.MAX_SAFE_INTEGER, stepLimit ?? Number.MAX_SAFE_INTEGER);
  const latest = useRef({ min, bound, step, onValue });
  useLayoutEffect(() => { latest.current = { min, bound, step, onValue }; }, [min, bound, step, onValue]);

  const raw = String(value);
  const numeric = quantityValue(raw);
  const invalid = raw !== "" && (numeric === undefined || numeric < min || (max !== undefined && numeric > max)
    || (numeric - min) % step !== 0);
  useLayoutEffect(() => {
    if (meridian) ref.current?.setCustomValidity(invalid ? "Enter a quantity in range." : "");
  }, [meridian, invalid]);

  function nudge(input: HTMLInputElement, direction: 1 | -1) {
    const state = latest.current;
    const next = steppedQuantity(input.value, { min: state.min, max: state.bound, step: state.step }, direction);
    if (next === undefined) return;
    input.value = String(next);
    state.onValue(input.value);
  }

  useEffect(() => {
    const input = ref.current;
    if (!meridian || !input) return;
    const damage = input.closest(".damage-source");
    const control = damage ? input.closest<HTMLElement>(".quantity-stepper") ?? input : input;
    const reset = () => { wheelProgress.current = undefined; };
    function wheel(event: WheelEvent) {
      if (!input || event.defaultPrevented || input.disabled || input.readOnly || (!damage && input.ownerDocument.activeElement !== input)
        || !input.ownerDocument.hasFocus() || event.ctrlKey || event.metaKey || event.altKey || event.shiftKey) {
        reset();
        return;
      }
      const delta = quantityWheel(wheelProgress.current?.progress, event);
      const state = latest.current;
      if (!delta || steppedQuantity(input.value, { min: state.min, max: state.bound, step: state.step }, delta.direction) === undefined) {
        reset();
        return;
      }
      event.preventDefault();
      wheelProgress.current = delta;
      if (delta.complete) nudge(input, delta.direction);
    }
    control.addEventListener("wheel", wheel, { passive: false });
    input.addEventListener("blur", reset);
    control.addEventListener("pointerleave", reset);
    input.ownerDocument.defaultView?.addEventListener("blur", reset);
    return () => {
      control.removeEventListener("wheel", wheel);
      input.removeEventListener("blur", reset);
      control.removeEventListener("pointerleave", reset);
      input.ownerDocument.defaultView?.removeEventListener("blur", reset);
      reset();
    };
  }, [meridian]);

  if (!meridian) return <label className={className}>
    {!labelAfter && label}
    <input {...inputProps} type="number" min={min} max={max} step={step} value={value} aria-label={accessibleName}
      onChange={event => onValue(event.currentTarget.value)} />
    {labelAfter && label}
    {suffix}
  </label>;

  const disabled = inputProps?.disabled || inputProps?.readOnly;
  const limits = { min, max: bound, step };
  return <div className={["quantity-field", className].filter(Boolean).join(" ")}>
    <label htmlFor={id}>{label}</label>
    <div className="quantity-stepper">
      <button type="button" aria-label={"Decrease " + accessibleName}
        disabled={disabled} aria-disabled={steppedQuantity(raw, limits, -1) === undefined || undefined}
        onClick={() => { if (ref.current) nudge(ref.current, -1); }}>−</button>
      <input {...inputProps} ref={ref} id={id} type="text" inputMode="numeric" role="spinbutton" value={raw}
        aria-label={accessibleName} aria-valuemin={min} aria-valuemax={max} aria-valuenow={numeric}
        aria-invalid={invalid || undefined} onChange={event => {
          const next = event.currentTarget.value;
          const amount = quantityValue(next);
          if (next === "" || (min < 0 && next === "-") || (amount !== undefined && (amount >= 0 || min < 0))) onValue(next);
        }} onKeyDown={event => {
          if (event.nativeEvent.isComposing) return;
          if (event.key === "Enter") {
            event.preventDefault();
          } else if (!disabled && !event.ctrlKey && !event.metaKey && !event.altKey && !event.shiftKey
            && (event.key === "ArrowUp" || event.key === "ArrowDown")) {
            event.preventDefault();
            event.stopPropagation();
            nudge(event.currentTarget, event.key === "ArrowUp" ? 1 : -1);
          }
        }} />
      <button type="button" aria-label={"Increase " + accessibleName}
        disabled={disabled} aria-disabled={steppedQuantity(raw, limits, 1) === undefined || undefined}
        onClick={() => { if (ref.current) nudge(ref.current, 1); }}>+</button>
    </div>
    {suffix}
  </div>;
}
