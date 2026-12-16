import { useState } from "react";
import type { Guest } from "./api";
import type { useAccountTableSettings } from "./useAccountTableSettings";
import { TableSettings } from "./TableSettings";
import { DEFAULT_TABLE_PREFERENCES } from "./tablePreferences";
import { useViewerSizing } from "./TableCardViewer";
import { DeckAppearance } from "./tabletop/DeckStyleStudio";
import { readLook } from "./tabletop/deckAppearance";
import { roster } from "./tabletop/motion/figureCatalog";
import { sleeveName } from "./tabletop/sleeveArt";
import { useArrivalAppearance } from "./tabletop/arrivalAppearance";
import { useMeridianDeviceOptions } from "./tabletop/renderingOptions";

type Props = { guest: Guest; account: ReturnType<typeof useAccountTableSettings>; meridian: boolean };

export function ProfilePreferences({ guest, account, meridian }: Props) {
  const [defaults, setDefaults] = useState(() => readLook(guest.guest_id));
  const [editing, setEditing] = useState(false);
  const device = useMeridianDeviceOptions(guest.guest_id, meridian);
  const arrival = useArrivalAppearance();
  const sizing = useViewerSizing(meridian);
  const sleeve = defaults.sleeve ?? device.sleeve.active?.sleeve.style;
  return <section className="profile-tools" aria-label="Preferences and shortcuts">
    <div className="profile-shortcuts">
      <a href="#/decks/owned">My decks</a>
      <a href="#/practice">Practice</a>
      <a href="#/replay-playlists">Replay playlists</a>
    </div>
    {meridian && <details className="profile-deck-defaults" onToggle={event => setEditing(event.currentTarget.open)}>
      <summary>Default deck style
        <span>{defaults.figure ? roster[defaults.figure].name : "Seat character"} · {sleeve ? sleeveName(sleeve) : "Seat sleeve"}</span>
      </summary>
      {editing && <DeckAppearance embedded guest={guest.guest_id} name="Default deck style"
        onSaved={() => setDefaults(readLook(guest.guest_id))} />}
    </details>}
    <TableSettings ownerName={guest.display_name} value={account.preferences} colors={account.colors}
      onColors={account.updateColors} sizing={sizing} meridianOptions={meridian ? device : undefined}
      arrivalAppearance={meridian && device.motion && import.meta.env.VITE_TABLETOP_ARRIVALS_ENABLED !== "0" ? arrival : undefined}
      onChange={(key, value) => account.updatePreferences(current => ({ ...current, [key]: value }))}
      onApplyLayout={layout => account.updatePreferences(current => ({ ...current, ...layout }))}
      onReset={() => account.updatePreferences(current => ({
        ...DEFAULT_TABLE_PREFERENCES, rightRailOrder: [...DEFAULT_TABLE_PREFERENCES.rightRailOrder],
        laptopLayout: current.laptopLayout, phoneLayout: current.phoneLayout, spectatorLayout: current.spectatorLayout,
      }))} />
    {account.problem ? <div className="profile-sync" role="status">Table settings couldn’t sync.
      <button type="button" className="quiet-button" onClick={account.retry}>Retry</button>
    </div> : account.saving && <p className="profile-sync" role="status">Saving table settings…</p>}
  </section>;
}
