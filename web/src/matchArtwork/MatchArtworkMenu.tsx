import { useContext, useEffect, useState } from "react";
import { errorMessage, request } from "../api";
import { ArtworkContext } from "./context.ts";
import { type OwnChoices, SAVED_ARTWORK, type Status } from "./types.ts";

export function MatchArtworkMenu() {
  const scope = useContext(ArtworkContext);
  const [opened, setOpened] = useState(false);
  const [own, setOwn] = useState<OwnChoices>();
  const [selected, setSelected] = useState(SAVED_ARTWORK);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const path = scope?.path;
  useEffect(() => {
    if (!opened || !path) return;
    let current = true;
    void request<OwnChoices>(path + "/mine").then((value) => {
      if (current) { setOwn(value); setSelected(value.selected ?? (value.original ? "" : SAVED_ARTWORK)); }
    }).catch((caught) => {
      if (current) setError(errorMessage(caught, "Couldn’t load match artwork."));
    });
    return () => { current = false; };
  }, [opened, path]);

  async function apply() {
    if (!scope || !own) return;
    setBusy(true);
    setError("");
    const choice = own.choices.find((row) => row.id === selected);
    try {
      const status = await request<Status>(scope.path + "/selection", {
        method: "PUT", body: JSON.stringify({ deck: choice?.deck ?? null, revision: choice?.id ?? null,
          use_default: selected === SAVED_ARTWORK }),
      });
      scope.update(status);
      setOwn({ ...own, selected: choice?.id ?? null, original: selected === "" });
    } catch (caught) {
      setError(errorMessage(caught, "Couldn’t select match artwork."));
    } finally {
      setBusy(false);
    }
  }

  return <details onToggle={(event) => { if (event.currentTarget.open) setOpened(true); }}>
    <summary>Match artwork</summary>
    <p>Saved artwork appears on revealed cards. Your hand is visible only to you.</p>
    {error && <p role="alert">{error}</p>}
    {own && (
      <div className="stack-form">
        {own.choices.length === 0 && <p>No approved artwork matches your submitted deck.</p>}
        <label>Artwork revision
          <select aria-label="Match artwork revision" value={selected} disabled={busy}
            onChange={(event) => setSelected(event.target.value)}>
            <option value={SAVED_ARTWORK}>Latest approved deck artwork</option>
            <option value="">Original artwork</option>
            {own.choices.map((choice) => <option key={choice.id} value={choice.id}>{choice.name}</option>)}
          </select>
        </label>
        <button type="button" className="secondary-button" disabled={busy || selected === (own.selected ?? (own.original ? "" : SAVED_ARTWORK))}
          onClick={() => void apply()}>Apply artwork to this match</button>
      </div>
    )}
  </details>;
}
