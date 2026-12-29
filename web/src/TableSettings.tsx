import { ViewerSizingSettings } from "./TableCardViewer";
import { useState } from "react";
import { arrivalStyles, entries, type ArrivalStyle } from "./tabletop/arrivalAppearance";
import { worldIds, worlds, worldSetting } from "./tabletop/scene/worlds";
import { SpellStyles } from "./tabletop/SpellStyles";
import { AudioSettings } from "./tabletop/audio/AudioControls";
import { SleevePicker } from "./tabletop/SleevePicker";
import { readCombatMotion,type useMeridianDeviceOptions } from "./tabletop/renderingOptions";
import {
  BATTLEFIELD_LANES,
  CARD_SIZE_ZONES,
  captureTableLayout,
  DEFAULT_TABLE_COLORS,
  TABLE_LAYOUT_SLOTS,
  MAX_CARD_SIZE,
  MAX_HAND_PANEL_HEIGHT,
  MIN_CARD_SIZE,
  MIN_HAND_PANEL_HEIGHT,
  type CardSizeZone,
  type RightRailPanel,
  type TableColors,
  type TablePreferences,
  type TableLayout,
} from "./tablePreferences";
import "./table-settings-owner.css";

const tableColorPresets = [
  ["Forest", DEFAULT_TABLE_COLORS],
  ["Midnight", { accent: "#a9c6ff", background: "#232b54" }],
  ["Ember", { accent: "#ffd08f", background: "#472626" }],
] as const;

export function CardSizeSlider({ label, value, onChange }: {
  label: string;
  value: number;
  onChange: (next: number) => void;
}) {
  return <label className="card-size-slider">
    <span>{label}</span><output>{Math.round(value * 100)}%</output>
    <input aria-label={label} aria-valuetext={`${Math.round(value * 100)} percent`} type="range"
      min={MIN_CARD_SIZE} max={MAX_CARD_SIZE} step={0.05} value={value}
      onChange={(event) => onChange(Number(event.target.value))} />
  </label>;
}

export function TableSettings({
  ownerName,
  value,
  colors,
  onChange,
  onColors,
  onReset,
  onApplyLayout,
  opponentSeats = [],
  arrivalAppearance,
  sizing, meridianOptions,
  sleeveSeat,
  embedded = false,
}: {
  ownerName: string;
  value: TablePreferences;
  colors: TableColors;
  onChange: <K extends keyof TablePreferences>(key: K, next: TablePreferences[K]) => void;
  onColors: (next: TableColors) => void;
  onReset: () => void;
  onApplyLayout: (layout: TableLayout) => void;
  opponentSeats?: readonly Exclude<TablePreferences["opponentView"], "all">[];
  arrivalAppearance?: { style: ArrivalStyle; select: (style: ArrivalStyle) => void };
  sizing?: React.ComponentProps<typeof ViewerSizingSettings>["sizing"];
  meridianOptions?: ReturnType<typeof useMeridianDeviceOptions>;
  sleeveSeat?: string;
  embedded?: boolean;
}) {
  const Container = embedded ? "div" : "details";
  const firstPanel = value.rightRailOrder[0];
  const [sizeZone, setSizeZone] = useState<CardSizeZone>("battlefield");
  const zoneLabel = CARD_SIZE_ZONES.find(([zone]) => zone === sizeZone)?.[1];
  function setFirstPanel(panel: RightRailPanel) {
    onChange("rightRailOrder", [panel, ...value.rightRailOrder.filter((item) => item !== panel)]);
  }
  return (
    <Container className="table-settings" data-testid="table-settings" data-meridian-settings={Boolean(meridianOptions) || undefined}>
      {!embedded && <summary>Table settings</summary>}
      <section className="table-settings-owner" aria-label="Settings owner">
        <p>Signed in as <strong>{ownerName}</strong></p>
        <p>Your layout and colors follow this sign-in across games on this server.</p>
      </section>
      {meridianOptions && <AudioSettings />}
      {meridianOptions && sizing && <div className="viewer-sizing-settings">Card viewer <ViewerSizingSettings sizing={sizing} /></div>}
      <div className="table-settings-grid">
        {meridianOptions && <>
          <label className="check-setting"><input type="checkbox" checked={meridianOptions.scene}
            disabled={!meridianOptions.sceneAvailable}
            onChange={event => meridianOptions.update("scene", event.target.checked)} /> 3D battlefield</label>
          <label className="check-setting"><input type="checkbox" checked={meridianOptions.motion}
            disabled={!meridianOptions.motionAvailable}
            onChange={event => meridianOptions.update("motion", event.target.checked)} /> Board animations</label>
          <label className="check-setting"><input type="checkbox" checked={meridianOptions.globalShortcuts}
            onChange={event => meridianOptions.update("globalShortcuts", event.target.checked)} /> Global table shortcuts</label>
          <label>Alt key for hover preview
            <select value={meridianOptions.hoverPreview.toggleAlt ? "toggle" : "hold"}
              onChange={event => meridianOptions.update("hoverPreview", {
                ...meridianOptions.hoverPreview, toggleAlt: event.target.value === "toggle",
              })}>
              <option value="hold">Hold to inspect</option>
              <option value="toggle">Press to toggle</option>
            </select>
          </label>
          <label>Hover preview
            <select value={meridianOptions.hoverPreview.mode} onChange={event => {
              const mode = event.target.value;
              if (mode === "card-and-text" || mode === "text-first" || mode === "off") {
                meridianOptions.update("hoverPreview", { ...meridianOptions.hoverPreview, mode });
              }
            }}>
              <option value="card-and-text">Card + text</option><option value="text-first">Text first</option>
              <option value="off">Off</option>
            </select>
          </label>
          {meridianOptions.contactAvailable && meridianOptions.scene && meridianOptions.motion &&
            <label>Combat motion
              <select value={meridianOptions.combatMotion}
                onChange={event=>meridianOptions.update("combatMotion",readCombatMotion(event.currentTarget.value))}>
                <option value="impact">Animated attacks</option>
                <option value="amount">Damage numbers only</option>
              </select>
            </label>}
          {meridianOptions.sharedMap ? <div>Table map · {meridianOptions.environment === "quiet" || meridianOptions.environment === "random"
            ? "Quiet felt" : worlds[meridianOptions.environment].name}</div> : <label>Table environment
            <select value={meridianOptions.environment} disabled={!meridianOptions.scene}
              onChange={event => meridianOptions.update("environment", worldSetting(event.currentTarget.value))}>
              <option value="random">Match the table</option>
              {worldIds.map(key => <option key={key} value={key}>{worlds[key].name}</option>)}
              <option value="quiet">Quiet felt</option>
            </select>
          </label>}
          {meridianOptions.scene && meridianOptions.motion && meridianOptions.environment!=="quiet" &&
            <small className="environment-hint">
              {meridianOptions.environment==="random" ? "Click an empty part of the table to explore." :
                worlds[meridianOptions.environment].caption+" by clicking empty space on the board."}
            </small>}
          {meridianOptions.scene && meridianOptions.motion &&
            <SpellStyles value={meridianOptions.effects} change={next => meridianOptions.update("effects", next)} />}
          {sleeveSeat && <SleevePicker options={meridianOptions.sleeve} seat={sleeveSeat} />}
          <CardSizeSlider label="Hover preview size" value={meridianOptions.hoverPreview.scale}
            onChange={scale => meridianOptions.update("hoverPreview", { ...meridianOptions.hoverPreview, scale })} />
        </>}
        {arrivalAppearance && <label>Arrival effect
          <select value={arrivalAppearance.style} onChange={(event) => {
            const style = arrivalStyles.find(option => option === event.target.value);
            if (style) arrivalAppearance.select(style);
          }}>
            {arrivalStyles.map(key => <option key={key} value={key}>{entries[key].name}</option>)}
          </select>
        </label>}
        <div className="compact-table-size">
          <CardSizeSlider label="Table card size" value={value.cardScale} onChange={(next) => onChange("cardScale", next)} />
        </div>
        <fieldset className="battlefield-size-settings">
          <legend>Battlefield lane sizes</legend>
          {BATTLEFIELD_LANES.map(([lane, label]) => <CardSizeSlider key={lane}
            label={label} value={value.battlefieldLaneScale[lane] ?? 1}
            onChange={(next) => onChange("battlefieldLaneScale", { ...value.battlefieldLaneScale, [lane]: next })} />)}
          <small>Larger lanes make space by compacting neighboring lanes.</small>
          <button type="button" className="link-button" onClick={() => onChange("battlefieldLaneScale", {})}>
            Reset lane sizes
          </button>
        </fieldset>
        <label>Hand height <output>{value.handPanelHeight} px</output><input aria-label="Hand panel height"
          aria-valuetext={`${value.handPanelHeight} pixels`} type="range"
          min={MIN_HAND_PANEL_HEIGHT} max={MAX_HAND_PANEL_HEIGHT} step={10} value={value.handPanelHeight}
          onChange={(event) => onChange("handPanelHeight", Number(event.target.value))} /></label>
        <label className="check-setting"><input type="checkbox" checked={value.handArtFocused}
          onChange={(event) => onChange("handArtFocused", event.target.checked)} /> Use art crops at medium hand height</label>
        <label>Right rail width <input aria-label="Right rail width" type="range" min={260} max={520} step={10} value={value.rightRailWidth} onChange={(event) => onChange("rightRailWidth", Number(event.target.value))} /></label>
        <label>Right rail first <select value={firstPanel} onChange={(event) => setFirstPanel(event.target.value as RightRailPanel)}><option value="stack">Stack</option><option value="activity">Activity</option><option value="card">Card viewer</option></select></label>
        <label>Board density <select value={value.boardDensity} onChange={(event) => onChange("boardDensity", event.target.value as TablePreferences["boardDensity"])}><option value="comfortable">Comfortable</option><option value="compact">Compact</option></select></label>
        <label className="check-setting"><input type="checkbox" checked={value.handAutoCollapse} onChange={(event) => onChange("handAutoCollapse", event.target.checked)} /> Auto-collapse empty hand</label>
        <label className="check-setting"><input type="checkbox" checked={value.inspectorCollapsed} onChange={(event) => onChange("inspectorCollapsed", event.target.checked)} /> Collapse card viewer</label>
        <label className="check-setting"><input type="checkbox" checked={value.compactPhaseRail} onChange={(event) => onChange("compactPhaseRail", event.target.checked)} /> Compact phase rail</label>
        <label className="check-setting"><input type="checkbox" checked={value.activityVisible} onChange={(event) => onChange("activityVisible", event.target.checked)} /> Show recent activity</label>
        <label className="check-setting"><input type="checkbox" checked={value.seatPatterns}
          onChange={(event) => onChange("seatPatterns", event.target.checked)} /> High-contrast seat patterns</label>
        <button type="button" className="secondary-button" data-testid="reset-table-settings" onClick={onReset}>Reset table layout</button>
      </div>
      <fieldset className="saved-table-layouts">
        <legend>Saved layouts</legend>
        <ul>{TABLE_LAYOUT_SLOTS.map(([slot, label]) => {
          const layout = value[slot];
          return <li key={slot}>
            <strong>{label}</strong>
            <div className="saved-table-layout-actions">
              <button type="button" className="quiet-button" aria-label={"Save current as " + label}
                onClick={() => onChange(slot, captureTableLayout(value))}>
                {layout ? "Update saved layout" : "Save current"}
              </button>
              <button type="button" className="secondary-button" aria-label={"Use " + label + " layout"} disabled={!layout}
                onClick={() => layout && onApplyLayout(layout)}>Use layout</button>
            </div>
          </li>;
        })}</ul>
      </fieldset>
      {opponentSeats.length > 1 && <details className="zone-size-settings">
        <summary>Opponent board widths</summary>
        <div className="table-settings-grid">{opponentSeats.map((seat) => <label key={seat}>
          Seat {seat} width <output>{value.opponentWidths[seat] ?? 100}%</output>
          <input type="range" aria-label={`Seat ${seat} board width`} min={50} max={200} step={5}
            value={value.opponentWidths[seat] ?? 100}
            onChange={(event) => onChange("opponentWidths", { ...value.opponentWidths, [seat]: Number(event.target.value) })} />
        </label>)}</div>
      </details>}
      <details className="zone-size-settings">
        <summary>Table colors</summary>
        <div className="table-color-presets" role="group" aria-label="Table color presets">
          {tableColorPresets.map(([name, preset]) => <button key={name} type="button" className="secondary-button"
            aria-pressed={colors.accent === preset.accent && colors.background === preset.background}
            onClick={() => onColors({ ...preset })}>
            <span className="theme-swatch" aria-hidden="true" style={{ background: preset.accent }} />{name}
          </button>)}
        </div>
        <div className="table-settings-grid table-custom-colors">
          <label>Accent <input type="color" value={colors.accent}
            onChange={(event) => onColors({ ...colors, accent: event.target.value })} /></label>
          <label>Background tint <input type="color" value={colors.background}
            onChange={(event) => onColors({ ...colors, background: event.target.value })} /></label>
        </div>
      </details>
      <details className="zone-size-settings">
        <summary>Card sizes by zone</summary>
        <div className="table-settings-grid">
          <label>Zone to resize
            <select aria-label="Zone to resize" value={sizeZone} onChange={(event) => setSizeZone(event.target.value as CardSizeZone)}>
              {CARD_SIZE_ZONES.map(([zone, label]) => <option key={zone} value={zone}>{label}</option>)}
            </select>
          </label>
          <CardSizeSlider label={`${zoneLabel} card size`} value={value.zoneCardScale[sizeZone] ?? 1}
            onChange={(next) => onChange("zoneCardScale", { ...value.zoneCardScale, [sizeZone]: next })} />
          <button type="button" className="secondary-button" onClick={() => onChange("zoneCardScale", {})}>Reset zone sizes</button>
        </div>
        <small>Zone sizes are relative to the table card size.</small>
      </details>
    </Container>
  );
}
