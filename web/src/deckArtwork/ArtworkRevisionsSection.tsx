import type { Dispatch, SetStateAction } from "react";
import type { ArtworkWorkspace, Face } from "../deckArtworkWorkspace";

export function ArtworkRevisionsSection({
  deckName,
  data,
  selected,
  approved,
  checked,
  setChecked,
  revisionName,
  setRevisionName,
  sharingArtwork,
  busy,
  focusedOracle,
  oracle,
  face,
  label,
  changeSelectedRevision,
  selectArtworkForFace,
  run,
  write,
}: {
  deckName: string;
  data: ArtworkWorkspace;
  selected: ArtworkWorkspace["revisions"][number] | undefined;
  approved: ArtworkWorkspace["candidates"];
  checked: string[];
  setChecked: Dispatch<SetStateAction<string[]>>;
  revisionName: string;
  setRevisionName: (value: string) => void;
  sharingArtwork: boolean;
  busy: boolean;
  focusedOracle: string | undefined;
  oracle: string;
  face: number;
  label: (value: Face) => string;
  changeSelectedRevision: (revision: string | null) => void;
  selectArtworkForFace: (choice: Face, candidate: string | null) => void;
  run: (operation: () => Promise<unknown>, refresh?: boolean) => Promise<void>;
  write: <T>(suffix: string, method: string, body: object) => Promise<T>;
}) {
  return <>
    <section className="deck-artwork-group" aria-label="Artwork revisions">
      <h3 tabIndex={-1} id="deck-artwork-revisions">Artwork revisions</h3>
      <p>{deckName} · {data.publication?.deck_public ? (sharingArtwork ? "Artwork shared on this public deck" : "Public deck · No artwork shared") : "Private deck"}</p>
      {approved.map((row) => <label key={row.id} className="deck-artwork-check">
        <input type="checkbox" checked={checked.includes(row.id)} disabled={busy}
          onChange={(event) => {
            const include = event.target.checked;
            setChecked((ids) => include
              ? [...ids.filter((id) => !approved.some((other) => (
                  other.id === id && other.oracle === row.oracle && other.face === row.face
                ))), row.id]
              : ids.filter((id) => id !== row.id));
          }} />
        Include {row.display_name ?? label(row)}{row.kind === "full_card" ? " · complete card" : ""}
      </label>)}
      <label>Artwork revision name
        <input value={revisionName} maxLength={80} onChange={(event) => setRevisionName(event.target.value)} />
      </label>
      <div className="deck-artwork-actions">
        <button type="button" className="secondary-button" disabled={busy || !revisionName.trim() || !checked.length}
          onClick={() => void run(async () => {
            await write("/revisions", "POST", { name: revisionName, candidates: checked });
            setRevisionName(""); setChecked([]);
          })}>Save artwork revision</button>
      </div>
      {data.revisions.map((row) => <div key={row.id} className="deck-artwork-row">
        <span>{row.name} · {row.faces.length} {row.faces.length === 1 ? "face" : "faces"}</span>
        <button type="button" className="secondary-button" disabled={busy || selected?.id === row.id}
          onClick={() => changeSelectedRevision(row.id)}>
          {selected?.id === row.id ? "Selected" : "Use this artwork revision"}
        </button>
      </div>)}
      {selected && <button type="button" className="quiet-button" disabled={busy}
        onClick={() => changeSelectedRevision(null)}>Use original artwork</button>}
    </section>
    {focusedOracle && selected?.faces.some((item) => item.oracle === oracle && item.face === face) &&
      <button type="button" className="secondary-button" disabled={busy}
        onClick={() => selectArtworkForFace({ oracle, face }, null)}>Use original printing for this card</button>}
    {selected && data.publication && <section className="deck-artwork-group" aria-label="Public artwork">
      <h3>Public artwork</h3>
      {data.publication.deck_public ? <>
        <p>{sharingArtwork ? "Visitors can see this artwork on the public deck."
          : "Anyone who opens this public deck revision can see the artwork you share."}</p>
        <div className="deck-artwork-actions">
          <button type="button" className="secondary-button" disabled={busy}
            onClick={() => void run(async () => {
              await write("/publication", "PUT", { revision: sharingArtwork ? null : selected.id });
            })}>
            {sharingArtwork ? "Stop sharing artwork" : "Share selected artwork"}
          </button>
        </div>
      </> : <p>Make this saved revision public to share the selected artwork.</p>}
    </section>}
  </>;
}
