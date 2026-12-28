import { useRef, useState } from "react";
import type { Guest } from "./api";
import type { useAccountTableSettings } from "./useAccountTableSettings";
import { TableSettings } from "./TableSettings";
import { DEFAULT_TABLE_PREFERENCES } from "./tablePreferences";
import { useViewerSizing } from "./TableCardViewer";
import { DeckAppearance } from "./tabletop/DeckStyleStudio";
import { readLook, useKeeperAccess } from "./tabletop/deckAppearance";
import { roster } from "./tabletop/motion/figureCatalog";
import { sleeveName } from "./tabletop/sleeveArt";
import { useArrivalAppearance } from "./tabletop/arrivalAppearance";
import { useMeridianDeviceOptions } from "./tabletop/renderingOptions";

type Props = { guest: Guest; account: ReturnType<typeof useAccountTableSettings>; meridian: boolean };

export function ProfilePreferences({ guest, account, meridian }: Props) {
  const canUseKeeper = useKeeperAccess(guest.guest_id);
  const readDefaults = () => readLook(guest.guest_id, undefined, canUseKeeper);
  const [defaults, setDefaults] = useState(readDefaults);
  const table = useRef<HTMLDialogElement>(null);
  const [tableOpen, setTableOpen] = useState(false);
  const device = useMeridianDeviceOptions(guest.guest_id, meridian);
  const arrival = useArrivalAppearance();
  const sizing = useViewerSizing(meridian);
  const sleeve = defaults.sleeve ?? device.sleeve.active?.sleeve.style;
  const sync = account.problem ? <div className="profile-sync" role="status">Table settings couldn’t sync.
    <button type="button" className="quiet-button" onClick={account.retry}>Retry</button>
  </div> : account.saving && <p className="profile-sync" role="status">Saving table settings…</p>;
  return <section className="profile-tools" aria-label="Preferences">
    {meridian && <DeckAppearance guest={guest.guest_id} name="Default deck style"
      defaultSummary={`${defaults.figure ? roster[defaults.figure].name : "Seat character"} · ${sleeve ? sleeveName(sleeve) : "Seat sleeve"}`}
      onSaved={() => setDefaults(readDefaults())} />}
    <button type="button" className="secondary-button" aria-haspopup="dialog" onClick={() => {
      setTableOpen(true);
      table.current?.showModal();
    }}>Table settings</button>
    <dialog ref={table} className="table-settings profile-settings-dialog" aria-labelledby="profile-settings-title"
      onClose={() => setTableOpen(false)}>
      <header>
        <h2 id="profile-settings-title">Table settings</h2>
        <button type="button" className="secondary-button" aria-label="Close table settings"
          onClick={() => table.current?.close()}>Close</button>
      </header>
      <div className="profile-settings-body">
        {tableOpen && sync}
        {tableOpen && <TableSettings embedded ownerName={guest.display_name} value={account.preferences} colors={account.colors}
          onColors={account.updateColors} sizing={sizing} meridianOptions={meridian ? device : undefined}
          arrivalAppearance={meridian && device.motion && import.meta.env.VITE_TABLETOP_ARRIVALS_ENABLED !== "0" ? arrival : undefined}
          onChange={(key, value) => account.updatePreferences(current => ({ ...current, [key]: value }))}
          onApplyLayout={layout => account.updatePreferences(current => ({ ...current, ...layout }))}
          onReset={() => account.updatePreferences(current => ({
            ...DEFAULT_TABLE_PREFERENCES, rightRailOrder: [...DEFAULT_TABLE_PREFERENCES.rightRailOrder],
            laptopLayout: current.laptopLayout, phoneLayout: current.phoneLayout, spectatorLayout: current.spectatorLayout,
          }))} />}
      </div>
    </dialog>
    {!tableOpen && sync}
  </section>;
}
