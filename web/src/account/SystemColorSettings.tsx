import { useState, type CSSProperties } from "react";
import type { useAccountTableSettings } from "../useAccountTableSettings";
import { colorRoles, DEFAULT_SYSTEM_COLORS, systemColorStyle, type SystemColors } from "./systemColors";
import "./systemColors.css";

export type ColorSettingsAccount = Pick<ReturnType<typeof useAccountTableSettings>,
  "ready" | "problem" | "saving" | "retry" | "systemColors" | "updateSystemColors">;

const labels: Record<keyof SystemColors, string> = {
  main: "Main", accent: "Accent", active: "Active button",
  inactive: "Inactive button", hover: "Hover", focus: "Keyboard focus",
};

export function SystemColorSettings({ account, disabled }: { account: ColorSettingsAccount; disabled: boolean }) {
  const [draft, setDraft] = useState<SystemColors>();
  const colors = draft ?? account.systemColors;
  const changed = colorRoles.some(role => colors[role] !== account.systemColors[role]);
  const style = systemColorStyle(colors);
  return <details className="system-colors">
    <summary>System colors
      <span aria-hidden="true">{colorRoles.map(role =>
        <i key={role} style={{ background: colors[role] }} />)}</span>
    </summary>
    <div className="system-colors-editor">
      <div className="system-colors-preview" role="img" aria-label="Live color preview"
        style={style as CSSProperties}>
        <strong>Preview</strong>
        <div><span>Active</span><span>Inactive</span><span>Hover</span></div>
      </div>
      <p>Choose a swatch to change its color. Text and shades adjust for contrast. The outline shows keyboard focus.</p>
      <div className="system-colors-fields">
        {colorRoles.map(role => <label key={role}>
          <input type="color" value={colors[role]} disabled={disabled || !account.ready}
            onChange={event => setDraft({ ...colors, [role]: event.currentTarget.value })} />
          {labels[role]}
        </label>)}
      </div>
      <div className="system-colors-actions">
        <button type="button" disabled={disabled || !account.ready || !changed}
          onClick={() => { account.updateSystemColors(colors); setDraft(undefined); }}>Save colors</button>
        <button type="button" className="secondary-button" disabled={disabled || !account.ready}
          onClick={() => setDraft(DEFAULT_SYSTEM_COLORS)}>Use defaults</button>
        {changed && <button type="button" className="link-button" onClick={() => setDraft(undefined)}>Undo</button>}
      </div>
      {account.problem ? <p role="alert">Account settings could not sync.{" "}
        <button type="button" className="link-button" onClick={account.retry}>Retry</button></p>
        : <p role="status">{!account.ready ? "Loading colors…" : account.saving ? "Saving…"
          : changed ? "Preview only. Save to apply across your account." : "Using account colors."}</p>}
    </div>
  </details>;
}
